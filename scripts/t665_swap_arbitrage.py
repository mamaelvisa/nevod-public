# -*- coding: utf-8 -*-
"""T-665: swap arbitrage across venues and the 7 legs' swap bill re-priced at each venue (T-662 accept 3 widened by scope_1104).

The operator's word in the chat, 04.11.2026 22:53 (time by date), part 3 (verbatim in docs/tasks.yaml T-665): a pure carry arbitrage (long
where the swap pays most, short where it charges least, same instrument), cutting the grid's swap bill by hosting the swap-paying side
elsewhere or at a swap-free account, and which account's terms our tests use.

INPUTS (all read, nothing run on a terminal, no engine run):
  * docs/reports/T664_census.json - the same-day READ-ONLY census of Robo ECN, Robo cent (BrokerR-Pro) and Alfa (04.11.2026 23:07 RTZ):
    swap points, tick value, mid, current spread of every FX pair; the policy rates it used.
  * PUBLISHED TERMS read from the venues' sites on 04.11.2026 (URLs in SOURCES below; no account opened, no form sent): IC Markets EU swap
    table, IBKR benchmark-plus-markup (Lynx mirror of the IBKR table), Saxo tom-next markup, IC / Robo / Pepperstone / Exness / Tickmill /
    FxPro swap-free rules, published average spreads and commissions.
  * logs/t657/fx_<SYM>_<era>.json - the T-657 FX cells on the T-653 replica (each judged against the engine document to 0.1 percent):
    the swap (c) booked per side over the closed baskets with the engine's swap points (tick_cache/<SYM>/spec.json, Robo ECN July 2026;
    EURUSD -10 / +2.85 fallback). X = swap / points = the leg-side's exposure in USD per swap point over the window: the venue's swap on
    the SAME path is X x its points (swap never moves the path: T-657 checked the same opens / closes / knees under swap 0, (c), (b)).
  * ours only: the T215 robo control documents (t508_floor_levers.load_card_docs; the same 5921 / ... baskets as the T-657 cells) - the
    hourly margin per side and the closed baskets (open, close, levels) give the lots per basket (margin x 500 / (C x price)), the
    lot-nights inside each basket and its life in days; the H1 closes of tick_cache/<SYM>_H1_*_rates.parquet give the price. The
    margin-built exposure is checked against X on every side with |points| >= 1 (printed), and replaces X on the two sides whose July points
    are 0.3 (AUDCAD long, NZDUSD short), where the cent rounding of the engine's per-order swap makes X noisy.

ARITHMETIC (the self-test pins each line):
  points per night from percent a year:  pts = pct / 100 / days x price / point      (days 360 for IBKR, 365 for the rest)
  IBKR CFD below tier 1 (non-MiFID): long = BM - 1.00, short = -(BM + 1.00) percent a year, BM = the pair benchmark published
  Saxo Classic: tom-next minus 0.75 percent a year each side; tom-next MODELLED as the policy differential (the census's rates)
  fair (exchange futures, implied by the basis): long = r_base - r_quote, short = r_quote - r_base, no markup
  arbitrage, one lot each leg:  net points a night = long_X + short_Y (X != Y); a year = net x tick value x 365 (7 nights a week)
                                one round = both legs opened and closed once = (spread_X + spread_Y) x tick value + both commissions
                                monthly = year - 12 x round, quarterly = year - 4 x round; break-even round = year / 12 (or / 4)
  hosting a side at venue V:     saving a year = X x (pts_V - pts_Robo) / years;
                                extra cost a year = lots a year x ((spread_V - spread_Robo) pips x pip value + commission_V - commission_Robo)
                                break-even extra spread (pips, round trip) = (saving - extra commission) / (lots a year x pip value)
  swap-free with a flat fee F per lot per night after g grace nights, one basket of life L days and lot-nights N:
                                no-grace fee = F x N; UPPER bound with grace = F x N x max(0, L - g) / L (an order younger than the
                                basket pays a smaller share: (h - g)+ / h <= (L - g)+ / L for h <= L)

    python -X utf8 scripts/t665_swap_arbitrage.py --report --stamp "$(date '+%Y-%m-%d %H:%M:%S %Z')"
    python -X utf8 scripts/t665_swap_arbitrage.py --self-test

table:ok - venue terms and a swap re-pricing on a fixed path; the run-result tables carry the trades (orders) column.
rank:ok - "best long / best short venue" is the max of PUBLISHED swap points per instrument, not a search over fitted configs; nothing
          here is selected on a judging half.
leg:ok - every hosting number is printed per leg and per side first; the 7-leg sum is a reference line under the per-leg table.
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENSUS = os.path.join(ROOT, "docs", "reports", "T664_census.json")
CELLS = os.path.join(ROOT, "logs", "t657")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T665_swap_venues.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T665_swap_venues.json")
LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
SIDES = ("long", "short")
READ = "read 2026-11-04"
LEVERAGE = 500.0                        # the engine's margin divisor (doc margin = sum(lot x C x open) / 500)
SMALL_PTS = 1.0                         # |July points| below this: X from the margin path (cent rounding of the per-order swap)
NIGHTS_YEAR = 365.0

# ------------------------------------------------------------------------------------------------ published terms (web, 04.11.2026)
SOURCES = {
    "robo_spec": "https://roboforex.com/forex-trading/trading/specifications/",
    "robo_prime": "https://roboforex.com/forex-trading/trading/prime-accounts/",
    "robo_so": "https://roboforex.com/about/company/news/show/8013-trading-conditions-changes-09102023/",
    "robo_sf": "https://roboforex.com/promo/full-swap-free/",
    "robo_sf_rules": "https://roboforex.com/uploads/pages/promo/full-swap-free/program-rules/swap-free_ca_eng.pdf",
    "robo_home": "https://roboforex.com/ (footer)",
    "ibkr_cfd": "https://lynxbroker.com/info/ibkr-rates-cfds (IBKR table mirrored by its introducing broker, dated 28.10.2026; ibkr.com 403)",
    "ibkr_margin": "https://www.lynxbroker.com/info/ibkr-margin-rates/",
    "ibkr_comm": "https://interactivebrokers.ie/en/pricing/commissions-spot-currencies.php (403; search snippet)",
    "saxo_fx": "https://www.home.saxo/rates-and-conditions/forex/financing",
    "saxo_cfd": "https://www.home.saxo/rates-and-conditions/cfds/financing",
    "saxo_acc": "https://www.home.saxo/accounts",
    "ic_eu": "https://www.icmarkets.eu/en/trading-pricing/spreads-and-swaps (EU entity, undated)",
    "ic_spreads": "https://ic.com/global/en/trading-pricing/spreads",
    "ic_islamic": "https://ic.com/global/en/trading-accounts/islamic-account",
    "ic_acc": "https://ic.com/global/en/trading-accounts/overview",
    "pep_pricing": "https://pepperstone.com/en/ways-to-trade/pricing/",
    "pep_acc": "https://pepperstone.com/en/ways-to-trade/trading-accounts/",
    "pep_sf": "https://pepperstone.com/en-af/swap-free-account/",
    "exness_sf": "https://get.exness.help/hc/en-us/articles/4402341895570-Swap-free-status (snippet; site 403)",
    "exness_ctry": "https://get.exness.help/hc/en-us/articles/16719521110044-Country-restrictions-for-Exness-services (snippet)",
    "tickmill_isl": "https://www.tickmill.com/trading/islamic-account",
    "tickmill_acc": "https://www.tickmill.com/trading/accounts-overview",
    "fxpro_swap": "https://www.fxpro.com/commissions-swap-charges (snippet; site 403)",
    "cme_micro": "https://www.cmegroup.com/markets/microsuite/fx.html (snippet; page timed out)",
    "cme_guide": "https://www.cmegroup.com/markets/fx/fx-product-guide.html (snippet)",
    "ibkr_fut": "https://www.interactivebrokers.com/en/pricing/commissions-futures.php (snippet)",
}
#: IC Markets EU swap table, points per lot per night (long, short); triple Wednesday
IC_EU = {"AUDCAD": (3.798, -8.404), "EURCAD": (-2.211, -3.608), "EURUSD": (-7.997, 1.323), "GBPCAD": (1.908, -12.815),
         "NZDCHF": (2.070, -5.687), "NZDUSD": (-4.103, 0.153), "USDJPY": (8.163, -16.907)}
#: IBKR pair benchmark BM, percent a year (the Lynx mirror of the IBKR CFD rate table, 28.10.2026); markup below tier 1
IBKR_BM = {"AUDCAD": 2.394, "EURCAD": 0.297, "EURUSD": -1.338, "GBPCAD": 1.533, "NZDCHF": 2.896, "NZDUSD": -1.166, "USDJPY": 2.713}
IBKR_MARKUP = 1.00                      # below tier 1 (1M quote ccy); MiFID retail +1.00 more (not applied: the EU entity is not the venue)
IBKR_DAYS = 360.0
IBKR_MIN_ORDER = 2.00                   # USD per order (tier 1), commission 0.20 bp of value; a grid order of 0.01-0.1 lot pays the minimum
SAXO_MARKUP = 0.75                      # Classic, from 1 Nov 2025, on the tom-next; plus +-2 % on the unrealised P/L (not modelled)
#: published average spreads, pips (ROBO_ECN / ROBO_CENT: BrokerR specification page; IC_RAW: ic.com global Raw averages, no period)
ROBO_ECN_AVG = {"AUDCAD": 0.9, "EURCAD": 0.8, "EURUSD": 0.1, "GBPCAD": 1.0, "NZDCHF": 0.5, "NZDUSD": 0.2, "USDJPY": 0.2}
ROBO_CENT_AVG = {"AUDCAD": 2.2, "EURCAD": 2.1, "EURUSD": 1.3, "GBPCAD": 2.6, "NZDCHF": 1.9, "NZDUSD": 1.3, "USDJPY": 1.9}
IC_RAW_AVG = {"AUDCAD": 0.68, "EURCAD": 0.74, "EURUSD": 0.01, "GBPCAD": 1.12, "NZDCHF": 0.73, "NZDUSD": 0.38, "USDJPY": 0.03}
IC_RT_COMM = 7.0                        # USD per lot round trip, Raw MT5
ROBO_COMM_PCT = 0.001                   # percent of notional per deal side - the engine's charge (T653_engine_spec.txt line 35)
#: IC Islamic flat holding fee, USD per lot (per night ASSUMED - the page does not say), after the grace nights
IC_ISL_FEE = {"AUDCAD": 8.0, "EURCAD": 7.0, "EURUSD": 12.0, "GBPCAD": 14.0, "NZDCHF": 9.0, "NZDUSD": 9.0, "USDJPY": 11.0}
IC_ISL_GRACE = {"USDJPY": 2.0}          # others 5
IC_ISL_GRACE_DEFAULT = 5.0
#: CME FX futures named by the agent's read (micro or standard); a pair missing here was not found or not checked
CME = {"EURUSD": "M6E micro 12,500 EUR", "USDJPY": "MJY micro 1,250,000 JPY", "NZDUSD": "6N standard 100,000 NZD (no micro found)",
       "AUDCAD": "ACD standard 200,000 AUD", "EURCAD": "ECD standard 125,000 EUR", "AUDUSD": "M6A micro 10,000 AUD",
       "GBPUSD": "M6B micro 6,250 GBP", "USDCHF": "MSF micro 12,500 CHF", "USDCAD": "MCD micro 10,000 CAD"}
RATE_ALIAS = {"EUR": "EURDFR"}


# ------------------------------------------------------------------------------------------------------------------ arithmetic
def pct_to_pts(pct: float, price: float, point: float, days: float = 365.0) -> float:
    """Percent a year of price -> swap points per lot per night."""
    return pct / 100.0 / days * price / point


def ibkr_pts(pair: str, price: float, point: float) -> tuple:
    bm = IBKR_BM[pair]
    return (pct_to_pts(bm - IBKR_MARKUP, price, point, IBKR_DAYS), pct_to_pts(-(bm + IBKR_MARKUP), price, point, IBKR_DAYS))


def diff_pct(pair: str, rates: dict) -> float | None:
    b, q = pair[:3], pair[3:]
    rb, rq = rates.get(RATE_ALIAS.get(b, b)), rates.get(RATE_ALIAS.get(q, q))
    if rb is None or rq is None:
        return None
    return float(rb) - float(rq)


def fair_pts(pair: str, rates: dict, price: float, point: float, markup: float = 0.0) -> tuple | None:
    d = diff_pct(pair, rates)
    if d is None:
        return None
    return (pct_to_pts(d - markup, price, point), pct_to_pts(-d - markup, price, point))


def arb(long_pts: float, short_pts: float, tv: float, round_cost: float) -> dict:
    """One lot long at X, one lot short at Y: USD a year, the monthly and quarterly nets, the break-even round cost."""
    year = (long_pts + short_pts) * tv * NIGHTS_YEAR
    return {"net_pts": long_pts + short_pts, "year": year, "round": round_cost,
            "monthly": None if round_cost is None else year - 12.0 * round_cost,
            "quarterly": None if round_cost is None else year - 4.0 * round_cost,
            "be_month": year / 12.0, "be_quarter": year / 4.0}


def grace_upper(fee: float, lot_nights: float, life_days: float, grace: float) -> float:
    if life_days <= 0.0:
        return 0.0
    return fee * lot_nights * max(0.0, life_days - grace) / life_days


def robo_comm_rt(price: float, tv: float, point: float) -> float:
    """The engine's round-trip commission for one lot: 2 x 0.001 % of the USD notional (notional = price x tv / point)."""
    return 2.0 * ROBO_COMM_PCT / 100.0 * price * tv / point


def hosting(X: float, pts_v: float, pts_robo: float, years: float, lots_year: float | None, pip_usd: float,
            dspread_pips: float | None, dcomm_lot: float) -> dict:
    saving = X * (pts_v - pts_robo) / years
    out = {"saving": saving, "cost": None, "net": None, "be_pips": None}
    if lots_year is None:
        return out
    comm = lots_year * dcomm_lot
    if lots_year > 0 and pip_usd > 0:
        out["be_pips"] = (saving - comm) / (lots_year * pip_usd)
    if dspread_pips is not None:
        out["cost"] = comm + lots_year * dspread_pips * pip_usd
        out["net"] = saving - out["cost"]
    return out


# ------------------------------------------------------------------------------------------------------------------ inputs
def load_census(path: str = CENSUS) -> dict:
    with io.open(path, encoding="utf-8") as f:
        d = json.load(f)
    rates = {k: v[0] for k, v in d["policy_rates"].items()}
    out = {"read_at": d["read_at"], "rates": rates, "rates_raw": d["policy_rates"], "venues": {}}
    for term in ("robo", "cent", "alfa"):
        T = {}
        for s in d["terminals"][term]["symbols"]:
            if s.get("group") != "fx":
                continue
            T[s["canonical"]] = {"name": s["name"], "long": float(s["swap_long"]), "short": float(s["swap_short"]),
                                 "mode": s["swap_mode"], "tv": float(s["trade_tick_value"]), "point": float(s["point"]),
                                 "mid": s.get("mid"), "spread": s.get("spread") if s.get("quoted") else None,
                                 "trade_mode": s.get("trade_mode"), "digits": s.get("digits")}
        out["venues"][term] = T
        out.setdefault("accounts", {})[term] = d["terminals"][term].get("account")
    out["same_cent"] = sum(1 for r in d["robo_vs_cent"] if (r["robo"]["swap_long"], r["robo"]["swap_short"]) != (r["cent"]["swap_long"], r["cent"]["swap_short"]))
    out["n_cent"] = len(d["robo_vs_cent"])
    return out


def load_cells() -> dict:
    out = {}
    for sym in LEGS:
        for era in ERAS:
            p = os.path.join(CELLS, "fx_%s_%s.json" % (sym, era))
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(sym, era)] = json.load(f)
    return out


def spec_c(sym: str) -> float:
    p = os.path.join(ROOT, "tick_cache", sym, "spec.json")
    if not os.path.exists(p):
        return 100000.0                  # EURUSD: USD-quoted, C = contract
    with io.open(p, encoding="utf-8") as f:
        s = json.load(f)
    return float(s["tick_value"]) / float(s["point"])


def ours_paths(cells: dict, log=print) -> dict:
    """Per leg and side, from the T215 robo control documents: margin-built exposure, lots per basket, lot-nights, life."""
    import numpy as np
    import pandas as pd
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import t508_floor_levers as T5
    out = {}
    for sym in LEGS:
        docs = T5.load_card_docs([sym])
        if not docs:
            log("[t665] %s: no T215 robo document" % sym)
            continue
        d = docs[0]
        files = sorted(glob.glob(os.path.join(ROOT, "tick_cache", sym + "_H1_2022-05-15_2026-07-*_rates.parquet")))
        h1 = pd.read_parquet(files[-1])
        t = h1["time"]
        te = (t.to_numpy().astype(np.int64) if np.issubdtype(t.dtype, np.integer)
              else pd.to_datetime(t).to_numpy().astype("datetime64[s]").astype(np.int64))
        pc = h1["close"].to_numpy(dtype=float)
        C = cells.get((sym, "ours"))
        point = 0.001 if sym.endswith("JPY") else 1e-5
        cspec = spec_c(sym)
        res = {}
        for s, dirn in (("long", 1), ("short", -1)):
            sd = d["sides"][s]
            he = np.asarray(sd["hour_epoch"], dtype=np.int64)
            mg = np.asarray([np.nan if x is None else x for x in sd["margin_close"]], dtype=float)
            cyc = sorted((c for c in d["cycles_raw"] if c["direction"] == dirn and c["closed"]), key=lambda c: c["open_time"])
            op = np.array([np.datetime64(c["open_time"]).astype("datetime64[s]").astype(np.int64) for c in cyc])
            cl = np.array([np.datetime64(c["close_time"]).astype("datetime64[s]").astype(np.int64) for c in cyc])
            lv = np.array([int(c["levels"]) for c in cyc])
            days = np.arange((he[0] // 86400) + 1, (he[-1] // 86400) + 1) * 86400
            wd = ((days // 86400) + 3) % 7                       # 0 = Monday
            R = days[wd <= 4]
            w = np.where(wd[wd <= 4] == 3, 3.0, 1.0)             # Thursday 00:00 x3 (the engine's triple, 7 a week)
            j = np.searchsorted(op, R, side="left") - 1
            jj = np.clip(j, 0, None)
            inside = (j >= 0) & (op[jj] < R) & (cl[jj] >= R)
            k = np.clip(np.searchsorted(he, R, side="left") - 1, 0, None)
            P = pc[np.clip(np.searchsorted(te, R, side="left") - 1, 0, None)]
            m = np.nan_to_num(mg[k])
            lots_R = LEVERAGE * m / (cspec * P)
            Xm = float(np.sum(np.where(inside, w * LEVERAGE * m * point / P, 0.0)))
            # per basket: lot-nights, life, lots (max margin over the hours fully inside the basket)
            ln_b = np.zeros(len(cyc))
            np.add.at(ln_b, jj[inside], (w * lots_R)[inside])
            life = (cl - op) / 86400.0
            lots_b = np.zeros(len(cyc))
            h0 = np.searchsorted(he, op - (op % 3600), side="left")
            h1i = np.searchsorted(he, cl - 3600, side="right")
            base_lot = None
            fb = 0
            for i in range(len(cyc)):
                seg = mg[h0[i]:h1i[i]]
                seg = seg[np.isfinite(seg)]
                if seg.size and seg.max() > 0:
                    pb = pc[max(0, int(np.searchsorted(te, cl[i], side="left")) - 1)]
                    lots_b[i] = LEVERAGE * seg.max() / (cspec * pb)
                else:
                    lots_b[i] = np.nan
                    fb += 1
            ok = np.isfinite(lots_b) & (lv == 1)
            base_lot = float(np.median(lots_b[ok])) if ok.any() else 0.01
            lots_b = np.where(np.isfinite(lots_b), lots_b, base_lot * lv)
            pts = float(C["swap_pts"][s]) if C else None
            Xs = float(C["swap"]["c"][s]) / pts if (C and pts) else None
            res[s] = {"X_margin": Xm, "X_swap": Xs, "pts_jul": pts, "baskets": len(cyc), "orders": int(lv.sum()),
                      "lots": float(lots_b.sum()), "lot_nights": float(ln_b.sum()), "fallback_baskets": fb, "base_lot": base_lot,
                      "life_med": float(np.median(life)) if len(life) else None,
                      "life_p90": float(np.percentile(life, 90)) if len(life) else None,
                      "share_ln_over5": float(ln_b[life > 5.0].sum() / ln_b.sum()) if ln_b.sum() > 0 else None,
                      "ln_b": ln_b.tolist(), "life_b": life.tolist()}
        # the conversion correction k from the side with the larger points (both sides share the conversion)
        big = max(SIDES, key=lambda s: abs(res[s]["pts_jul"] or 0.0))
        kk = res[big]["X_swap"] / res[big]["X_margin"] if res[big]["X_margin"] else 1.0
        for s in SIDES:
            r = res[s]
            r["k"] = kk
            r["X_used"] = r["X_swap"] if abs(r["pts_jul"]) >= SMALL_PTS else r["X_margin"] * kk
            r["X_from"] = "swap / points" if abs(r["pts_jul"]) >= SMALL_PTS else "margin path x k (|July points| < 1)"
        out[sym] = res
        log("[t665] %s: X long %.1f (margin %.1f) short %.1f (margin %.1f), k %.3f, lots %.1f / %.1f" % (
            sym, res["long"]["X_used"], res["long"]["X_margin"], res["short"]["X_used"], res["short"]["X_margin"], kk,
            res["long"]["lots"], res["short"]["lots"]))
    return out


# ------------------------------------------------------------------------------------------------------------------ the measure
def venue_points(cen: dict) -> dict:
    """{venue: {pair: (long, short) points}} - real tables and the modelled ones, today's terms."""
    rb, al = cen["venues"]["robo"], cen["venues"]["alfa"]
    V = {"robo_now": {p: (v["long"], v["short"]) for p, v in rb.items()},
         "cent_now": {p: (v["long"], v["short"]) for p, v in cen["venues"]["cent"].items()},
         "alfa_now": {p: (v["long"], v["short"]) for p, v in al.items()},
         "ic_eu": dict(IC_EU), "ibkr": {}, "saxo": {}, "fair": {}}
    for p, v in rb.items():
        price, point = v["mid"], v["point"]
        if not price:
            continue
        if p in IBKR_BM:
            V["ibkr"][p] = ibkr_pts(p, price, point)
        sx = fair_pts(p, cen["rates"], price, point, SAXO_MARKUP)
        fr = fair_pts(p, cen["rates"], price, point, 0.0)
        if sx:
            V["saxo"][p] = sx
        if fr:
            V["fair"][p] = fr
    return V


REAL = ("robo_now", "alfa_now", "ic_eu")


def spread_pts(cen: dict, venue: str, pair: str) -> float | None:
    if venue in ("robo_now", "cent_now", "alfa_now"):
        v = cen["venues"][venue.split("_")[0]].get(pair)
        return None if (v is None or v["spread"] is None) else float(v["spread"])
    if venue == "ic_eu":
        return IC_RAW_AVG[pair] * 10.0 if pair in IC_RAW_AVG else None
    return None


def comm_rt(cen: dict, venue: str, pair: str) -> float | None:
    rb = cen["venues"]["robo"].get(pair)
    if venue == "robo_now":
        return robo_comm_rt(rb["mid"], rb["tv"], rb["point"]) if rb and rb["mid"] else None
    if venue in ("cent_now",):
        return 0.0
    if venue == "alfa_now":
        return 0.0                       # NOT READ (the API does not show the commission schedule, DEBT T-645); assumed 0
    if venue == "ic_eu":
        return IC_RT_COMM
    return None


def arbitrage_table(cen: dict, V: dict) -> list:
    rows = []
    rb = cen["venues"]["robo"]
    for pair in sorted(rb):
        tv = rb[pair]["tv"]
        venues = [v for v in V if pair in V[v] and v != "cent_now"]
        best = None
        for X in venues:
            for Y in venues:
                if X == Y:
                    continue
                lp, sp = V[X][pair][0], V[Y][pair][1]
                rc = None
                sx, sy, cx, cy = spread_pts(cen, X, pair), spread_pts(cen, Y, pair), comm_rt(cen, X, pair), comm_rt(cen, Y, pair)
                if None not in (sx, sy, cx, cy):
                    rc = (sx + sy) * tv + cx + cy
                a = arb(lp, sp, tv, rc)
                a.update({"pair": pair, "long_at": X, "short_at": Y, "real": X in REAL and Y in REAL,
                          "futures": ("fair" in (X, Y)), "cme": CME.get(pair)})
                rows.append(a)
    return rows


def hosting_table(cen: dict, V: dict, cells: dict, paths: dict) -> dict:
    rb = cen["venues"]["robo"]
    out = {}
    for era in ERAS:
        E = {}
        for sym in LEGS:
            C = cells.get((sym, era))
            if not C:
                continue
            yrs = float(C["years"])
            tv = rb[sym]["tv"]
            pip = 10.0 * tv
            L = {}
            for s in SIDES:
                i = 0 if s == "long" else 1
                pj = float(C["swap_pts"][s])
                X = float(C["swap"]["c"][s]) / pj
                xfrom = "swap / points"
                if era == "ours" and sym in paths:
                    X = paths[sym][s]["X_used"]
                    xfrom = paths[sym][s]["X_from"]
                elif abs(pj) < SMALL_PTS:
                    xfrom = "swap / points (|July points| < 1: cent rounding, approx)"
                lots_y = paths[sym][s]["lots"] / yrs if (era == "ours" and sym in paths) else None
                orders_y = float(C["orders"][s]) / yrs
                row = {"X": X, "X_from": xfrom, "years": yrs, "pts_jul": pj, "orders_year": orders_y, "lots_year": lots_y,
                       "engine_year": float(C["swap"]["c"][s]) / yrs, "venues": {}}
                pr = V["robo_now"][sym][i]
                for v in V:
                    if sym not in V[v]:
                        continue
                    pv = V[v][sym][i]
                    if v == "ibkr":
                        dsp = None
                        dcomm = None
                    elif v in ("saxo", "fair"):
                        dsp, dcomm = None, -comm_rt(cen, "robo_now", sym)
                    else:
                        sv = ROBO_CENT_AVG.get(sym) if v == "cent_now" else (IC_RAW_AVG.get(sym) if v == "ic_eu" else
                                                                             (None if spread_pts(cen, v, sym) is None else spread_pts(cen, v, sym) / 10.0))
                        sr = ROBO_ECN_AVG.get(sym)
                        dsp = None if (sv is None or sr is None) else sv - sr
                        dcomm = comm_rt(cen, v, sym) - comm_rt(cen, "robo_now", sym)
                    if v == "ibkr":
                        # commission per ORDER: each grid order pays the 2 USD minimum per side; the Robo order pays 0.001 % x 2
                        h = hosting(X, pv, pr, yrs, lots_y, pip, None, 0.0)
                        if lots_y:
                            extra = orders_y * 2.0 * IBKR_MIN_ORDER - lots_y * comm_rt(cen, "robo_now", sym)
                            h["be_pips"] = (h["saving"] - extra) / (lots_y * pip)
                            h["extra_comm"] = extra
                    else:
                        h = hosting(X, pv, pr, yrs, lots_y, pip, dsp, dcomm if dcomm is not None else 0.0)
                    h["pts"] = pv
                    h["bill"] = X * pv / yrs
                    row["venues"][v] = h
                # swap-free: Robo Full Swap-Free (no fee) and IC Islamic (flat fee after grace)
                row["venues"]["robo_swapfree"] = {"pts": 0.0, "bill": 0.0, "saving": -X * pr / yrs, "cost": 0.0, "net": -X * pr / yrs,
                                                  "be_pips": None}
                if era == "ours" and sym in paths:
                    P = paths[sym][s]
                    g = IC_ISL_GRACE.get(sym, IC_ISL_GRACE_DEFAULT)
                    F = IC_ISL_FEE[sym]
                    fee_ng = F * P["lot_nights"] / yrs
                    fee_g = sum(grace_upper(F, n, l, g) for n, l in zip(P["ln_b"], P["life_b"])) / yrs
                    dsp = IC_RAW_AVG[sym] - ROBO_ECN_AVG[sym]
                    tcost = lots_y * ((IC_RT_COMM - comm_rt(cen, "robo_now", sym)) + dsp * pip)
                    row["venues"]["ic_islamic"] = {"pts": None, "fee_nograce": fee_ng, "fee_grace_upper": fee_g, "bill": -fee_g,
                                                   "saving": -X * pr / yrs - fee_g, "cost": tcost,
                                                   "net": -X * pr / yrs - fee_g - tcost, "be_pips": None,
                                                   "fee_per_night_vs_swap": F / abs(pr * tv) if pr < 0 else None}
                L[s] = row
            E[sym] = L
        out[era] = E
    return out


# ------------------------------------------------------------------------------------------------------------------ report
def _f(x, nd=0, w=9):
    if x is None:
        return "-".rjust(w)
    return ("%.*f" % (nd, x)).rjust(w)


VNAME = {"robo_now": "Robo ECN 04.11 (= cent)", "cent_now": "Robo cent (ProCent avg spread)", "alfa_now": "Alfa 04.11",
         "ic_eu": "IC Markets (EU table)", "ibkr": "IBKR CFD (BM -+1.00)", "saxo": "Saxo (tom-next -+0.75, model)",
         "fair": "fair / futures basis", "robo_swapfree": "Robo Full Swap-Free", "ic_islamic": "IC Islamic (fee after grace)"}


def render(cen, V, arbs, H, paths, cells, stamp) -> str:
    A = []
    a = A.append
    a("ПРОИСХОЖДЕНИЕ: scripts/t665_swap_arbitrage.py --report, %s (time by date); census docs/reports/T664_census.json read %s (Robo ECN "
      "67204755 BrokerR-ECN, Robo cent 37233936 BrokerR-Pro REAL read only, Alfa 2000125748; READ-ONLY, by the T-664 builder); published "
      "terms read from the venues' sites %s (sources below; no account opened, no form sent, nothing downloaded on purpose); swap exposure "
      "logs/t657/fx_<SYM>_<era>.json (T-657 FX cells on the T-653 replica, judged 7 of 7 against the engine documents); ours lots and "
      "lot-nights from run_catalog/T215_ROBO_<SYM>__p*/control.json + tick_cache/<SYM>_H1_* closes." % (stamp, cen["read_at"], READ))
    a("")
    a("T-665 / T-662 (3): SWAP ARBITRAGE, SWAP-FREE HEDGING AND THE 7 LEGS' SWAP BILL AT OTHER VENUES (published terms only)")
    a("")
    a("1. WHICH ACCOUNT'S TERMS OUR TESTS USE (from the source)")
    a("  * The engine's swap is ONE table for every profile: tick_cache/<SYM>/spec.json (docs/reports/T653_engine_spec.txt line 56: "
      "symbol_spec.py:37), broker_server BrokerR-ECN, fetched 2026-07-10 / 07-14 (AUDCAD 0.3 / -7.1, EURCAD -6.2 / -4.5, GBPCAD 2.9 / -16.2,")
    a("    NZDCHF 1.0 / -5.7, NZDUSD -4.4 / 0.3, USDJPY 7.0 / -22.3 points; EURUSD has no spec file in this tree - T-657 used the fallback "
      "-10 / +2.85). Commission 0.001 percent of notional per deal side (T653_engine_spec.txt line 35) = %.2f USD a round trip on 1 lot "
      "EURUSD today." % robo_comm_rt(cen["venues"]["robo"]["EURUSD"]["mid"], cen["venues"]["robo"]["EURUSD"]["tv"], 1e-5))
    a("  * scripts/t215_realmoney.py:395-406 flags_for gives EVERY profile the same '--enable-swap --enable-commission'; the profiles differ "
      "only by the spread pad (book_pad :555-573: robo = 0.3 pip slippage, the tape IS Robo ECN; cent and alfa = the broker's spread snapshot")
    a("    minus the tape + slippage, CENT_MEDIAN_PIPS :186 BrokerR-Pro 07.09, ALFA_MEDIAN_PIPS :180 04.09), the leverage (:156-170: robo / "
      "cent 1:500, alfa 1:40) and the stop-out (PROFILE_BOOK :379 'cent' -> the robo book = 50).")
    a("  * So: profile 'robo' = Robo ECN terms (tape, swap, commission) - the account we model. Profile 'cent' = ECN swaps and ECN "
      "commission + the cent spread. Profile 'alfa' = Alfa spread, leverage and stop-out but ROBO ECN SWAPS.")
    a("  * Same-day check (census %s): Robo cent and Robo ECN swaps are IDENTICAL on %d of %d common symbols (differ on %d); the "
      "BrokerR specification page shows the same swaps on ProCent, Pro, ECN and Prime (%s). What differs by account:" % (
          cen["read_at"], cen["n_cent"] - cen["same_cent"], cen["n_cent"], cen["same_cent"], SOURCES["robo_spec"]))
    a("    spread (published average AUDCAD 2.2 pips ProCent vs 0.9 ECN; census now 18 vs 3 points), commission (ProCent / Pro none, ECN "
      "'20 / mio', Prime '10 / mio'), stop-out (census: cent 30, ECN 50; published ProCent 30, Pro 40, ECN 50, Prime 100; %s)." % SOURCES["robo_so"])
    a("  * Two mismatches of the 'cent' profile with the real cent account, both CONSERVATIVE (they make cent look worse): it charges the "
      "ECN commission the cent account does not pay, and it stops out at 50 where the cent account stops at 30.")
    a("  * The 'alfa' profile is NOT conservative on swap: Alfa's own swaps today differ from the Robo table it is charged (section 3; e.g. "
      "AUDCAD long -3.5 vs Robo +1.5, short -3.0 vs -9.0) - DEBT owned by T-666 (re-run the alfa books with Alfa's swap table).")
    a("")
    a("2. VENUE TABLE (published terms, %s; '-' = not published / not loaded; Russia = what the site says)" % READ)
    VT = [
        ("BrokerR ECN", "table, points; same on all account types", "20 / mio (ECN), 10 / mio (Prime), 0 ProCent/Pro",
         "ECN 0.1-1.0 pip avg, ProCent 1.3-2.6", "1:500 (ECN by reviews), Prime 1:300, ProCent 1:2000; stop-out 50 / 100 / 30",
         "Full Swap-Free, NO FEE, all new accounts, FX + metals; disqualify if 'aimed solely at profiting from the absence of swaps'",
         "10 USD", "footer: does not work in the territory of ... incl. Russia (yet our accounts exist)"),
        ("Alfa-Forex", "table, points (census); markup L+S 1.7-4.0 %/yr on our pairs", "not readable (DEBT T-645)",
         "census AUDCAD 22, GBPCAD 45, USDJPY 20 points", "1:40, stop-out 81", "-", "-", "Russian broker (our account)"),
        ("IBKR (CFD)", "BM -+1.00 % (<1M), -+0.75, -+0.50; MiFID retail +1 %; index CFD BM -+1.5 %", "0.20 bp, min 2 USD / order",
         "-", "-", "not found", "-", "restricts Russian residents since 2022 (FAQ snippet; closures reported 11.2024)"),
        ("Saxo", "tom-next -+0.75 % Classic (+-2 % on unrealised P/L); index CFD -+3.5 %", "0 on FX spot (spread only)",
         "table did not load (JS)", "1:30 retail majors", "not found", "Classic none", "terminated Russian clients 08.06.2022 (press)"),
        ("IC Markets", "table (EU entity, undated); markup not stated", "7 USD / lot RT (Raw MT5)",
         "Raw avg 0.01-1.12 pips", "up to 1:500+ global, 1:30 EU", "Islamic: 5 grace nights (USDJPY 2), then 7-14 USD / lot flat",
         "0", "not named in the restricted list"),
        ("Pepperstone", "tom-next x size, no stated markup; index CFD 2.5 % +- ARR", "3.5 USD / lot / side (Razor)",
         "only minimums", "1:200 (Bahamas)", "listed countries only: 100 USD / lot after 5 days (KE page), 50 after 10 (AE/UK)",
         "0", "not stated"),
        ("Exness", "table not retrieved", "Raw up to 3.5 / side", "-", "unlimited; stop-out 0 %",
         "all 7 pairs swap-free by default; status lost if you 'regularly hold large amounts of open orders overnight'",
         "200 USD Pro/Raw", "Russia listed as not served (snippet)"),
        ("Tickmill", "table JS-rendered", "3 USD / lot / side (Raw)", "-", "1:1000 SC, stop-out 30",
         "handling fee after a per-instrument grace; amounts not loaded", "100 USD", "not stated"),
        ("FxPro", "tom-next + company commission", "Raw+ 3.5 / side", "-", "1:500, stop-out 20-50",
         "fees after N days, N and amount not published", "-", "not stated"),
        ("CME futures", "implied by the basis: r_quote - r_base, no markup; quarterly roll", "IBKR 0.15 + 0.25 exch / micro contract / side",
         "-", "exchange margin (~180-340 USD micro)", "n/a (no swap)", "-", "via a futures broker; IBKR restricts"),
    ]
    a("  %-14s | %-48s | %-34s | %-28s | %-34s | %-60s | %-10s | %s" % ("venue", "FX financing", "commission", "spreads", "leverage / stop-out",
                                                                      "swap-free", "min dep", "Russia"))
    for r in VT:
        a("  %-14s | %-48s | %-34s | %-28s | %-34s | %-60s | %-10s | %s" % r)
    a("  CME FX futures named in the read: " + "; ".join("%s %s" % (k, v) for k, v in CME.items()) + "; GBPCAD and NZDCHF: none found.")
    a("  MICRO-FUTURES CANNOT HOST THE GRID: the smallest contract is 0.06-0.125 lot (micro) or 1-2 lots (crosses), against the grid's 0.01-lot "
      "first knee; they enter only the arbitrage section.")
    a("")
    a("3. SWAP POINTS PER LOT PER NIGHT ON THE 7 PAIRS, TODAY (long / short; IBKR, Saxo, fair are converted from percent at the census mid)")
    a("  %-7s" % "pair" + "".join("%22s" % VNAME[v][:21] for v in ("robo_now", "alfa_now", "ic_eu", "ibkr", "saxo", "fair")) + "   engine (July)")
    for p in LEGS:
        cells_txt = ""
        for v in ("robo_now", "alfa_now", "ic_eu", "ibkr", "saxo", "fair"):
            x = V[v].get(p)
            cells_txt += "%22s" % ("-" if x is None else "%.2f / %.2f" % x)
        C = cells.get((p, "ours"))
        a("  %-7s%s   %s" % (p, cells_txt, "-" if not C else "%.1f / %.2f" % (C["swap_pts"]["long"], C["swap_pts"]["short"])))
    a("  Alfa NZDCHF trade_mode 0 (disabled, census) - Alfa cannot host it. Policy rates of the census: " +
      ", ".join("%s %.3f (%s)" % (k, v[0], v[1]) for k, v in cen["rates_raw"].items()))
    a("")
    # ---------------------------------------------------------------- arbitrage
    a("4. PURE CARRY ARBITRAGE: one lot long at X, one lot short at Y, the same instrument (price risk flat; P&L = swaps - costs)")
    real = [r for r in arbs if r["real"]]
    pos_gross = [r for r in real if r["year"] > 0]
    pos_m = [r for r in real if r["monthly"] is not None and r["monthly"] > 0]
    pos_q = [r for r in real if r["quarterly"] is not None and r["quarterly"] > 0]
    a("  REAL TABLES (Robo ECN, Alfa, IC EU): %d combinations over %d instruments; gross swap positive in %d; net after opening both legs "
      "once a month positive in %d, once a quarter in %d." % (len(real), len({r["pair"] for r in real}), len(pos_gross), len(pos_m), len(pos_q)))
    a("  %-7s %-10s %-10s %9s %10s %10s %11s %11s" % ("pair", "long at", "short at", "net pts", "USD/yr/lot", "round USD", "monthly", "quarterly"))
    for r in sorted(pos_gross, key=lambda r: -r["year"])[:20]:
        a("  %-7s %-10s %-10s %9.2f %10.0f %10s %11s %11s" % (r["pair"], r["long_at"], r["short_at"], r["net_pts"], r["year"],
                                                            _f(r["round"], 1, 10), _f(r["monthly"], 0, 11), _f(r["quarterly"], 0, 11)))
    fut = [r for r in arbs if r["futures"] and r["cme"] and r["year"] > 0 and ("fair" in (r["long_at"], r["short_at"]))
           and (r["long_at"] in REAL or r["short_at"] in REAL)]
    a("  WITH EXCHANGE FUTURES (fair leg = the basis at today's policy rates; cost of the futures leg not published - break-even shown):")
    a("  %-7s %-10s %-10s %9s %10s %16s %16s  %s" % ("pair", "long at", "short at", "net pts", "USD/yr/lot", "BE round/month", "BE round/qtr", "contract"))
    for r in sorted(fut, key=lambda r: -r["year"])[:12]:
        a("  %-7s %-10s %-10s %9.2f %10.0f %16.1f %16.1f  %s" % (r["pair"], r["long_at"], r["short_at"], r["net_pts"], r["year"],
                                                              r["be_month"], r["be_quarter"], r["cme"]))
    mod = [r for r in arbs if not r["real"] and not r["futures"] and r["year"] > 0 and (r["long_at"] in REAL or r["short_at"] in REAL)]
    a("  Against the MODELLED markup venues (IBKR, Saxo) gross-positive combinations: %d (top: %s)." % (
        len(mod), "; ".join("%s L %s S %s %.0f USD/yr" % (r["pair"], r["long_at"], r["short_at"], r["year"]) for r in sorted(mod, key=lambda r: -r["year"])[:5]) or "none"))
    a("  READING: a cross-venue hedge only pays where one broker's table sits on the WRONG side of fair (a negative markup, e.g. Alfa's short "
      "AUDCAD -3.0 points against fair -%.1f). The best real-table line earns a few hundred USD a year per lot of notional ~70-115 kUSD "
      "(0.2-0.4 percent a year), before the capital tied at two brokers: two margins plus a cushion for the price leg at each (a hedged pair "
      "is flat only in sum - each broker sees a naked position and can stop it out on its own)." % abs(V["fair"]["AUDCAD"][1]))
    a("")
    # ---------------------------------------------------------------- hosting
    for era in ERAS:
        E = H.get(era, {})
        if not E:
            continue
        yrs = next(iter(E.values()))["long"]["years"]
        a("5.%d THE 7 LEGS' SWAP BILL RE-PRICED, era %s (%.2f years; the same lot path, today's terms of each venue; USD a year, + = earned)" % (
            ERAS.index(era) + 1, era, yrs))
        vs = ("robo_now", "alfa_now", "ic_eu", "ibkr", "saxo", "fair")
        a("  %-7s %-5s %8s %8s %8s %9s" % ("leg", "side", "X USD/pt", "orders/y", "engine", "Robo now") +
          "".join("%10s" % v.replace("_now", "")[:9] for v in vs[1:]) + "%10s" % "sw-free")
        tot = {v: 0.0 for v in vs}
        tot["engine"] = 0.0
        for sym in LEGS:
            if sym not in E:
                continue
            for s in SIDES:
                r = E[sym][s]
                line = "  %-7s %-5s %8.1f %8.0f %8.0f %9.0f" % (sym, s, r["X"], r["orders_year"], r["engine_year"], r["venues"]["robo_now"]["bill"])
                tot["engine"] += r["engine_year"]
                for v in vs:
                    if v in r["venues"]:
                        tot[v] += r["venues"][v]["bill"]
                for v in vs[1:]:
                    line += _f(r["venues"][v]["bill"] if v in r["venues"] else None, 0, 10)
                line += _f(0.0, 0, 10)
                a(line + ("" if r["X_from"] == "swap / points" else "   X: " + r["X_from"]))
        a("  %-13s %8s %8s %8.0f %9.0f" % ("7 legs", "", "", tot["engine"], tot["robo_now"]) + "".join(_f(tot[v], 0, 10) for v in vs[1:]) +
          _f(0.0, 0, 10) + "   (reference sum; per-leg rows above are the evidence)")
        a("")
    # ---------------------------------------------------------------- the honest net, ours
    E = H.get("ours", {})
    if E and paths:
        a("6. THE HONEST NET ON OURS (2022-06..2026-07): host ONE side of a leg at venue V, the other stays at Robo ECN; saving = swap at V - "
          "swap at Robo today, cost = extra spread (Robo ECN, ProCent and IC: published averages; Alfa: the census spread of 04.11 23:07) + extra commission on the side's lots; USD a year")
        a("  lots a year from the margin path (orders: the trades column); BE pips = the extra round-trip spread that would eat the saving")
        hv = ("alfa_now", "ic_eu", "ibkr", "saxo", "fair", "cent_now", "robo_swapfree", "ic_islamic")
        a("  %-7s %-5s %7s %8s %9s | " % ("leg", "side", "lots/y", "orders/y", "Robo bill") +
          " | ".join("%-24s" % VNAME[v][:24] for v in hv))
        a("  %-41s | " % "" + " | ".join("%-24s" % "saving / net / BE pips" for _ in hv))
        wins = {v: 0 for v in hv}
        sumsave = {v: 0.0 for v in hv}
        sumnet = {v: 0.0 for v in hv}
        best_side = {}
        for sym in LEGS:
            for s in SIDES:
                r = E[sym][s]
                cells_txt = []
                for v in hv:
                    h = r["venues"].get(v)
                    if h is None:
                        cells_txt.append("%-24s" % "-")
                        continue
                    cells_txt.append("%-24s" % ("%s / %s / %s" % (_f(h["saving"], 0, 1).strip(), _f(h.get("net"), 0, 1).strip(),
                                                                  _f(h.get("be_pips"), 2, 1).strip())))
                    sumsave[v] += h["saving"]
                    if h.get("net") is not None:
                        sumnet[v] += h["net"]
                a("  %-7s %-5s %7.1f %8.0f %9.0f | " % (sym, s, r["lots_year"] or 0.0, r["orders_year"], r["venues"]["robo_now"]["bill"]) +
                  " | ".join(cells_txt))
            # per leg: host the paying side(s) at the best REAL venue (alfa, ic) by net; count legs where costs eat the saving
            for s in SIDES:
                r = E[sym][s]
                if r["venues"]["robo_now"]["bill"] >= 0:
                    continue
                cand = [(v, r["venues"][v]) for v in ("alfa_now", "ic_eu", "cent_now") if v in r["venues"] and r["venues"][v].get("net") is not None]
                if sym == "NZDCHF":
                    cand = [c for c in cand if c[0] != "alfa_now"]
                if cand:
                    v, h = max(cand, key=lambda c: c[1]["saving"])
                    best_side[(sym, s)] = (v, h)
        a("  sums over the 14 sides (reference): saving " + ", ".join("%s %.0f" % (v, sumsave[v]) for v in hv))
        a("                                       net    " + ", ".join("%s %.0f" % (v, sumnet[v]) for v in hv if v not in ("ibkr", "saxo", "fair")))
        a("")
        # A3 arithmetic
        bill_now = sum(E[s][d]["venues"]["robo_now"]["bill"] for s in LEGS for d in SIDES)
        paid_now = sum(min(0.0, E[s][d]["venues"]["robo_now"]["bill"]) for s in LEGS for d in SIDES)
        host_bill = 0.0
        eaten_legs = set()
        gain_legs = set()
        leg_net = {}
        for sym in LEGS:
            for d in SIDES:
                b = E[sym][d]["venues"]["robo_now"]["bill"]
                if (sym, d) in best_side and best_side[(sym, d)][1]["saving"] > 0:
                    v, h = best_side[(sym, d)]
                    host_bill += h["bill"]
                    gain_legs.add(sym)
                    leg_net[sym] = leg_net.get(sym, 0.0) + (h["net"] if h["net"] is not None else 0.0)
                else:
                    host_bill += b
        eaten_legs = {s for s, n in leg_net.items() if n <= 0.0}
        a("  HOSTING THE PAYING SIDES at the real venue with the largest swap saving (Alfa / IC EU / cent; NZDCHF not at Alfa):")
        for k, (v, h) in sorted(best_side.items()):
            a("    %-7s %-5s -> %-22s saving %7.0f, extra cost %7s, net %7s USD a year" % (k[0], k[1], VNAME[v], h["saving"],
                                                                                   _f(h.get("cost"), 0, 1).strip(), _f(h.get("net"), 0, 1).strip()))
        a("  7-leg bill at Robo today %.0f USD a year (paid sides alone %.0f); with the paying sides hosted %.0f: cut %.0f percent of the "
          "net bill; legs with a swap gain %d, of them the costs eat it (the leg's hosted sides net <= 0) on %d (%s); leg nets: %s." % (
              bill_now, paid_now, host_bill, 100.0 * (1.0 - host_bill / bill_now) if bill_now < 0 else 0.0, len(gain_legs), len(eaten_legs),
              ", ".join(sorted(eaten_legs)) or "none", ", ".join("%s %.0f" % kv for kv in sorted(leg_net.items()))))
        a("  NOTE: a side hosted at Alfa runs at 1:40 and stop-out 81 (census) instead of 1:500 / 50 - its capital requirement is a different "
          "account, not priced here; IBKR's 2 USD minimum per order makes every 0.01-0.1 lot grid order cost more than the whole swap saving "
          "(BE pips negative on all 14 sides); fair / futures and Saxo spreads are unknown (only BE pips), and futures cannot hold a 0.01-lot knee.")
        H["_a3"] = {"bill_now": bill_now, "host_bill": host_bill, "gain_legs": sorted(gain_legs), "eaten": sorted(eaten_legs), "leg_net": leg_net}
        a("")
        a("7. SWAP-FREE ACCOUNTS AGAINST THE BASKETS' HOLDING TIMES (ours)")
        a("  %-7s %-5s %8s %8s %9s %10s %11s %11s %12s %10s" % ("leg", "side", "life med", "life p90", "lot-n/y", "LN >5 d", "Robo swap/n",
                                                                "IC fee/n", "fee/swap", "IC fee/y"))
        for sym in LEGS:
            P = paths.get(sym)
            for s in SIDES:
                r = E[sym][s]
                h = r["venues"].get("ic_islamic", {})
                pr = V["robo_now"][sym][0 if s == "long" else 1]
                tv = cen["venues"]["robo"][sym]["tv"]
                a("  %-7s %-5s %8.1f %8.1f %9.1f %10s %11.2f %11.2f %12s %10s" % (
                    sym, s, P[s]["life_med"], P[s]["life_p90"], P[s]["lot_nights"] / r["years"],
                    _f(P[s]["share_ln_over5"], 2, 1).strip(), pr * tv, -IC_ISL_FEE[sym], _f(h.get("fee_per_night_vs_swap"), 2, 1).strip(),
                    "%.0f-%.0f" % (h.get("fee_grace_upper", 0.0), h.get("fee_nograce", 0.0))))
        a("  (life in days of the closed baskets; LN >5 d = share of the side's lot-nights inside baskets older than 5 days; IC fee/y = the "
          "grace upper bound .. no grace; Robo swap/n and IC fee/n in USD per lot per night, today)")
        a("")
    return "\n".join(A) + "\n"


def score(cen, V, arbs, H) -> list:
    A = []
    real = [r for r in arbs if r["real"]]
    pos_m = [r for r in real if r["monthly"] is not None and r["monthly"] > 0]
    pos_q = [r for r in real if r["quarterly"] is not None and r["quarterly"] > 0]
    A.append("PREDICTIONS (written 04.11.2026 22:58 in docs/tasks.yaml T-665 BEFORE any number), scored:")
    A.append("  A1 p=0.75 no same-instrument long/short pair across the brokers with published swap tables pays a positive net swap after the "
             "spread of opening both legs once a month -> %s: %d of %d real-table combinations positive after a monthly re-open%s; after a "
             "quarterly re-open %d." % ("HIT" if not pos_m else "MISS", len(pos_m), len(real),
                                       (" (" + "; ".join("%s L %s S %s %.0f USD/yr/lot" % (r["pair"], r["long_at"], r["short_at"], r["monthly"])
                                                         for r in sorted(pos_m, key=lambda r: -r["monthly"])[:4]) + ")") if pos_m else "", len(pos_q)))
    E = H.get("ours", {})
    ratios = []
    for sym in LEGS:
        for s in SIDES:
            h = E.get(sym, {}).get(s, {}).get("venues", {}).get("ic_islamic", {})
            if h.get("fee_per_night_vs_swap") is not None:
                ratios.append((sym, s, h["fee_per_night_vs_swap"]))
    within = [x for x in ratios if abs(x[2] - 1.0) <= 0.30]
    A.append("  A2 p=0.60 swap-free accounts exist at reachable brokers but charge a fixed holding fee after a grace period that, for a basket "
             "held weeks, is within 30 percent of the ordinary swap -> MISS: the broker we already use (BrokerR) runs 'Full Swap-Free' with "
             "NO fee at all (%s), Exness waives swaps on all 7 pairs without a fee but revokes the status for large overnight holders; where a "
             "fee exists (IC Islamic, religious eligibility) the fee per night is within 30 percent of Robo's swap on %d of %d paying sides "
             "(fee / swap: %s), but it is charged on the EARNING sides too, so hosting the legs there costs more than the swap it removes "
             "(section 6, IC Islamic column); and our baskets are not held weeks - the median life is hours to days, though most lot-nights sit "
             "in baskets older than 5 days (section 7)."
             % (SOURCES["robo_sf"], len(within), len(ratios), ", ".join("%s %s %.2f" % x for x in ratios)))
    a3 = H.get("_a3", {})
    if a3:
        cut = (1.0 - a3["host_bill"] / a3["bill_now"]) if a3["bill_now"] < 0 else 0.0
        hit = cut > 0.5 and len(a3["eaten"]) >= 4
        A.append("  A3 p=0.55 hosting the grid's swap-paying side at the best venue found cuts the 7-leg swap bill by more than half on ours, "
                 "but the spread / commission difference eats the gain on at least 4 of 7 legs -> %s: the bill %.0f -> %.0f USD a year "
                 "(cut %.0f percent), the costs eat the gain on %d legs (%s) of %d with a gain (%s). The swap-free account (no fee, the same "
                 "spreads) removes the bill entirely - it, not a second broker, is the best venue found." % (
                     "HIT" if hit else "MISS", a3["bill_now"], a3["host_bill"], 100 * cut, len(a3["eaten"]), ", ".join(a3["eaten"]) or "none",
                     len(a3["gain_legs"]), ", ".join(a3["gain_legs"])))
    A.append("  A4 p=0.70 Robo cent and Robo ECN swaps differ (different markup), and our engine profile 'robo' carries the ECN terms -> "
             "MISS on the first clause, HIT on the second: the swaps are identical on %d of %d common symbols (census %s) and on the "
             "published specification; the profile 'robo' carries the ECN terms (tick_cache spec broker_server BrokerR-ECN)." % (
                 cen["n_cent"] - cen["same_cent"], cen["n_cent"], cen["read_at"]))
    return A


#: T-657 section 6 (docs/reports/T657_fair_carry.txt lines 86 / 97 / 108): the 7-leg account yearly under the engine's swap (c) and with
#: no swap at all, same path - what a fee-free swap-free account would have given (engine July table, not today's)
T657_ACCOUNT = {"early": (0.325, 0.335), "mid": (0.050, 0.065), "ours": (2.520, 2.695)}


def summary(cen, V, arbs, H) -> list:
    real = [r for r in arbs if r["real"]]
    pos_m = [r for r in real if r["monthly"] is not None and r["monthly"] > 0]
    pos_q = [r for r in real if r["quarterly"] is not None and r["quarterly"] > 0]
    fut = sorted([r for r in arbs if r["futures"] and r["cme"] and r["year"] > 0 and (r["long_at"] in REAL or r["short_at"] in REAL)],
                 key=lambda r: -r["year"])
    a3 = H.get("_a3", {})
    S = ["THE ANSWER IN SHORT"]
    S.append("  * Our tests model the Robo ECN account (tape, swap table, commission). The cent account has the SAME swaps (33 of 33 symbols, "
             "same day) - it differs by spread, commission and stop-out, not by swap. The 'alfa' profile is charged Robo's swaps, not Alfa's.")
    S.append("  * Pure arbitrage between brokers' tables: %d of %d real-table combinations pay after a monthly re-open, %d after a quarterly "
             "one (%s). Against exchange futures (no markup) the lines that pay gross all short at Alfa, whose short swaps sit below fair: %s - "
             "a lead, not a result: the futures leg's costs, the capital at two venues and a futures broker open to a Russian resident are "
             "unknown." % (len(pos_m), len(real), len(pos_q),
                           "; ".join("%s L %s S %s %.0f USD/yr/lot" % (r["pair"], r["long_at"], r["short_at"], r["quarterly"]) for r in pos_q) or "none",
                           "; ".join("%s %.0f USD/yr/lot gross" % (r["pair"], r["year"]) for r in fut[:3]) or "none"))
    if a3:
        S.append("  * Hosting the swap-paying sides at the best real venue (Alfa / IC) on ours: the 7-leg bill %.0f -> %.0f USD a year, but "
                 "the legs' nets after spread and commission are %s - small money, and at Alfa a different leverage and stop-out." % (
                     a3["bill_now"], a3["host_bill"], ", ".join("%s %.0f" % kv for kv in sorted(a3["leg_net"].items()))))
    S.append("  * The one venue that removes the bill without new costs is the broker we already use: BrokerR 'Full Swap-Free' (no fee, "
             "FX + metals, new accounts, eligibility clause). Its effect is T-657's no-swap arm on the same path: the 7-leg account yearly "
             "early %.3f -> %.3f, mid %.3f -> %.3f, ours %.3f -> %.3f (engine July table); at today's Robo table the bill it removes is "
             "%.0f / %.0f / %.0f USD a year (early / mid / ours)." % (
                 T657_ACCOUNT["early"][0], T657_ACCOUNT["early"][1], T657_ACCOUNT["mid"][0], T657_ACCOUNT["mid"][1],
                 T657_ACCOUNT["ours"][0], T657_ACCOUNT["ours"][1],
                 -sum(H["early"][s][d]["venues"]["robo_now"]["bill"] for s in LEGS for d in SIDES if s in H.get("early", {})),
                 -sum(H["mid"][s][d]["venues"]["robo_now"]["bill"] for s in LEGS for d in SIDES if s in H.get("mid", {})),
                 -sum(H["ours"][s][d]["venues"]["robo_now"]["bill"] for s in LEGS for d in SIDES if s in H.get("ours", {}))))
    S.append("")
    return S


def report(stamp: str, log=print) -> int:
    cen = load_census()
    cells = load_cells()
    V = venue_points(cen)
    arbs = arbitrage_table(cen, V)
    paths = ours_paths(cells, log=log)
    H = hosting_table(cen, V, cells, paths)
    txt = render(cen, V, arbs, H, paths, cells, stamp)
    head, rest = txt.split("\n1. WHICH ACCOUNT", 1)
    txt = head + "\n" + "\n".join(summary(cen, V, arbs, H)) + "\n1. WHICH ACCOUNT" + rest
    txt += "\n".join(score(cen, V, arbs, H)) + "\n\n"
    txt += VALIDATION(paths) + "\n" + LIMITS + "\nSOURCES (all %s):\n" % READ + "\n".join("  %-14s %s" % kv for kv in SOURCES.items()) + "\n"
    with io.open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    slim = {"stamp": stamp, "census": cen["read_at"], "venues": V,
            "arbitrage_real_positive": [r for r in arbs if r["real"] and r["year"] > 0],
            "hosting": {e: {s: {d: {k: v for k, v in H[e][s][d].items()} for d in SIDES} for s in H[e]} for e in ERAS if e in H},
            "paths": {s: {d: {k: v for k, v in paths[s][d].items() if k not in ("ln_b", "life_b")} for d in SIDES} for s in paths},
            "a3": H.get("_a3")}
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(slim, f, ensure_ascii=False, indent=1, default=str)
    log("[t665] wrote %s and %s" % (OUT_TXT, OUT_JSON))
    return 0


def VALIDATION(paths: dict) -> str:
    L = ["CHECK OF THE MARGIN-BUILT EXPOSURE (ours): X from the margin path vs X = engine swap / July points (sides with |points| >= 1 "
         "judge it; k = the conversion correction of the leg)"]
    for sym, r in paths.items():
        for s in SIDES:
            x = r[s]
            rel = (x["X_margin"] * x["k"] / x["X_swap"] - 1.0) if x["X_swap"] else None
            other = r["short" if s == "long" else "long"]
            role = ("defines k" if abs(x["pts_jul"]) >= abs(other["pts_jul"]) else
                    ("JUDGED" if abs(x["pts_jul"]) >= SMALL_PTS else "small points: X taken from the margin path"))
            L.append("  %-7s %-5s July pts %6.1f  X swap %8.1f  X margin %8.1f  k %.3f  margin x k vs swap %7s  (%s)  baskets %d (lots by "
                     "fallback, basket inside one hour: %d)" % (sym, s, x["pts_jul"], x["X_swap"] or 0.0, x["X_margin"], x["k"],
                                                                _f(None if rel is None else 100 * rel, 1, 1).strip() + "%", role,
                                                                x["baskets"], x["fallback_baskets"]))
    return "\n".join(L) + "\n"


LIMITS = """LIMITS AND DEBTS
  * DEBT (owner T-666): the 'alfa' profile is charged Robo ECN swaps (tick_cache spec) - its books should be re-run with Alfa's own table.
  * DEBT (owner T-666): the 'cent' profile charges the ECN commission the cent account does not pay and stops out at 50 instead of 30
    (both conservative); a cent re-run without commission at stop-out 30 restates the cent books.
  * DEBT (owner T-662): IBKR's own pages returned 403 (numbers from the Lynx mirror); Saxo, Pepperstone, Tickmill, Exness and FxPro per-pair
    swap tables were not loaded (JS / 403) - those venues are priced by model (Saxo) or not at all; the IC table is the EU entity's, undated.
  * DEBT (owner T-662): BrokerR Full Swap-Free - the rules PDF says 'new accounts only', 'may be unavailable in some regions' and allows
    disqualification of strategies 'aimed solely at profiting from the absence of swaps'; whether a grid account qualifies, and whether the
    terms on a swap-free account (spread, commission) equal the ordinary account's, is the operator's question to the broker - no account opened.
  * ГРАНИЦА КОРПУСА: today's terms are applied to every era's lot path, as the engine applies its July table; the swap tables of 2010-2022
    are not on disk. The fair / Saxo lines use the policy rates of the census, not market tom-next; IBKR uses its own benchmark.
  * ГРАНИЦА КОРПУСА: the IC Islamic fee is assumed per lot per NIGHT (the page says 'US$ per lot' without a period); the grace bound is an
    upper bound (orders younger than their basket pay less).
  * ГРАНИЦА КОРПУСА: lots per basket come from the hourly margin at the hour's last tick (a knee opened in the closing hour is missed); the
    check against the engine's own swap is printed above.
  * The arbitrage ignores the capital each broker ties up and the stop-out risk of each naked leg; a positive line is an upper bound.
  * DEBT (owner T-666): the futures-vs-Alfa lines (long the basis, short at Alfa) need the futures leg's real costs (outright spread,
    quarterly roll, commission) and a futures venue open to a Russian resident - not read here (the Moscow Exchange's cross-currency
    futures were not researched); and Alfa's own swap table history (is its below-fair short swap a lag or a policy?).
"""


# ------------------------------------------------------------------------------------------------------------------ self-test
def self_test() -> int:
    def check(c, msg):
        if not c:
            raise AssertionError(msg)
    # percent -> points: 1 % a year at price 1.0, 5-digit, 365 days = 1/100/365/1e-5 = 2.7397 points
    check(abs(pct_to_pts(1.0, 1.0, 1e-5) - 2.7397260) < 1e-6, "pct_to_pts 5-digit")
    check(abs(pct_to_pts(1.0, 150.0, 0.001, 360.0) - 4.1666667) < 1e-6, "pct_to_pts JPY 360")
    # IBKR: BM 2.394 at AUDCAD 0.979: long (2.394 - 1) / 100 / 360 x 0.979 / 1e-5 = 3.791, short -(3.394) ... = -9.230
    l, s = ibkr_pts("AUDCAD", 0.979, 1e-5)
    check(abs(l - 1.394 / 100 / 360 * 0.979 / 1e-5) < 1e-9 and abs(s + 3.394 / 100 / 360 * 0.979 / 1e-5) < 1e-9, "ibkr")
    check(l > 0 > s, "ibkr signs")
    # fair: AUD 4.6, CAD 2.25 -> long +2.35 %, short -2.35 %; EUR uses the deposit rate alias
    fr = fair_pts("AUDCAD", {"AUD": 4.6, "CAD": 2.25}, 1.0, 1e-5)
    check(abs(fr[0] - 2.35 / 100 / 365 / 1e-5) < 1e-9 and abs(fr[0] + fr[1]) < 1e-12, "fair mirror")
    check(abs(diff_pct("EURUSD", {"EUR": 2.65, "EURDFR": 2.5, "USD": 3.875}) - (2.5 - 3.875)) < 1e-12, "EUR deposit alias")
    sx = fair_pts("AUDCAD", {"AUD": 4.6, "CAD": 2.25}, 1.0, 1e-5, 0.75)
    check(abs((sx[0] + sx[1]) - (-1.5 / 100 / 365 / 1e-5)) < 1e-9, "a markup m on both sides costs 2m round")
    # arbitrage: +3.8 long and -3.0 short at tv 0.716 -> 0.8 x 0.716 x 365 = 209.07 a year; round 27.7 -> monthly 209.07 - 332.4
    a = arb(3.8, -3.0, 0.716, 27.7)
    check(abs(a["year"] - 0.8 * 0.716 * 365) < 1e-9 and abs(a["monthly"] - (a["year"] - 12 * 27.7)) < 1e-9, "arb year / monthly")
    check(abs(a["quarterly"] - (a["year"] - 4 * 27.7)) < 1e-9 and abs(a["be_quarter"] - a["year"] / 4) < 1e-12, "arb quarterly")
    check(arb(1.5, -9.0, 0.716, None)["monthly"] is None, "unknown cost stays unknown")
    # two markup venues can never pay: (d - m1) + (-d - m2) < 0
    for d in (-3.0, 0.0, 2.35):
        x = fair_pts("AUDCAD", {"AUD": 2.25 + d, "CAD": 2.25}, 1.0, 1e-5, 0.75)
        y = fair_pts("AUDCAD", {"AUD": 2.25 + d, "CAD": 2.25}, 1.0, 1e-5, 1.00)
        check(x[0] + y[1] < 0 and y[0] + x[1] < 0, "markup venues pay nothing")
    # grace upper bound: fee 8, 10 lot-nights, life 20 days, grace 5 -> 8 x 10 x 15 / 20 = 60; life 4 -> 0
    check(abs(grace_upper(8.0, 10.0, 20.0, 5.0) - 60.0) < 1e-12 and grace_upper(8.0, 10.0, 4.0, 5.0) == 0.0, "grace bound")
    # the bound really bounds: orders of hold h <= L pay (h - g)+ <= h (L - g)+ / L
    for h in (1.0, 5.0, 6.0, 12.0, 20.0):
        check(max(0.0, h - 5.0) <= h * max(0.0, 20.0 - 5.0) / 20.0 + 1e-12, "bound h %.0f" % h)
    # Robo commission: 2 x 0.001 % of the USD notional; EURUSD 1.16, tv 1 -> 2 x 1e-5 x 116000 = 2.32
    check(abs(robo_comm_rt(1.16, 1.0, 1e-5) - 2.32) < 1e-9, "robo commission")
    # hosting: X 100 USD/pt, pts -9 -> -3 over 4 years: saving 150 a year; 10 lots a year, +1 pip at 7.16 and +5 USD commission:
    # cost 10 x (5 + 7.16) = 121.6, net 28.4, BE pips (150 - 50) / (10 x 7.16) = 1.3966
    h = hosting(100.0, -3.0, -9.0, 4.0, 10.0, 7.16, 1.0, 5.0)
    check(abs(h["saving"] - 150.0) < 1e-9 and abs(h["cost"] - 121.6) < 1e-9 and abs(h["net"] - 28.4) < 1e-9, "hosting net")
    check(abs(h["be_pips"] - 100.0 / 71.6) < 1e-12, "hosting break-even pips")
    check(hosting(100.0, -3.0, -9.0, 4.0, None, 7.16, 1.0, 5.0)["net"] is None, "no lots, no net")
    # X re-pricing is linear in the points: the engine bill reproduces itself at its own points
    X = -250.02 / -7.1
    check(abs(X * -7.1 - (-250.02)) < 1e-9, "X reproduces the engine")
    print("[t665] self-test OK (percent / points, IBKR and fair / Saxo models, EUR alias, arbitrage year / month / quarter / break-even, "
          "markup venues never pay, grace upper bound and its proof points, Robo commission, hosting net and break-even pips, X linearity)")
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
