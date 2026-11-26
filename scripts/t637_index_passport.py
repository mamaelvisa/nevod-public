# -*- coding: utf-8 -*-
"""T-637: the INDEX PASSPORT on Robo - drift, tail and carry of the five cash indices BrokerR ECN trades, before any engine work
(02.11.2026). ZERO engine, NO download: it reads what already lies on D:.

WHY. The FX legs are fair random walks (T-631..T-633): the grid's only income is drift, and on FX the drift is chosen by the past.
Equity indices carry a STRUCTURAL drift (the equity premium). The question is whether that drift is larger than what the broker
charges to hold the long side, and what a buy-side ladder must survive.

INPUTS (named in the report with spans and gaps):
  * Dukascopy H1 bars D:/Nevod_duka_bars/bars/<SYM>_H1.parquet (BID) and <SYM>_ASK_H1.parquet (+ .meta.json), built for T-577 by
    scripts/duka_candles_fetch.py, END = 2022-06 BY DESIGN (the seam where T-577 hands over to Robo's own history). Only rows with
    traded = True are used (a filler is volume 0 and a flat bar). The path is the MID of bid and ask where both traded, the bid
    alone where the ask bar is missing.
  * Robo's own D1 bars D:/Nevod_robo_bars/.US500Cash_D1.parquet and .DE40Cash_D1.parquet (exported 2026-10-09 for T-578, server
    time): the only Robo prices of an index on this machine, and the only bars past 2022-06 - used for the 2022-2026 era of those
    two indices and for a level check of Dukascopy against Robo on the overlap.
  * The Robo specification docs/reports/T578_robo_symbols.json (read from the terminal's symbol_info on 2026-10-09 by
    scripts/t578_robo_census.py): swap_mode, swap_long, swap_short, contract size, tick size and value.

THE SWAP MODE. The spec records swap_mode = 5 for every index. In MetaTrader 5's ENUM_SYMBOL_SWAP_MODE, 5 is
SYMBOL_SWAP_MODE_INTEREST_CURRENT: the swap is an ANNUAL PERCENT of the instrument's current price, a 360-day bank year
(t578_robo_census.MODE_RU[5] = 'annual percent of the price'). So -8.6 means 8.6 percent a year of notional per 360 days of
charge. What the spec does NOT record is the triple-swap weekday (swap_3days was not read), so the nights charged per year are
BOUNDED: 7 nights a week (a triple day, the FX convention, 365 nights a year) or 5 nights a week (no triple day, 261). Gold
(XAUUSD, reference row) is swap_mode 1: points per lot per night, converted at the year's own price level.

DEFINITIONS (per index; per calendar year, per era, per span and per half of the span):
  drift      = (ln close_end - ln close_start) / years, years = calendar time between the two closes (log return per year);
  vol        = sqrt(sum of squared hourly log returns / years) (realized, weekend and overnight gaps included);
  spread     = median of (ask close - bid close) over the hours where both traded, in bp of the mid;
  swap cost  = |swap_long| x nights / 360 percent a year (mode 5, both night bounds); short likewise with swap_short;
  net carry  = drift - long swap cost - one round-trip spread a year (a permanently held long re-entered once a year; the log
               approximation: under mode 5 the charge is a constant share of the current price, so it subtracts from the log drift).
THE TAIL (T-632's definitions, adapted to bars - SAID OUT LOUD): the trip walk of scripts/t632_tail_passport.anchor_trips (imported,
it accepts any price series) on the LOG price. T-632 walked minute mids; here the minute path does not exist, so two bar paths:
  * CLOSE path (the hourly closes) - anchors are every close; Hill (t632.hill = reach_requirement.hill_tail, top 1/2/5 percent,
    k >= 20) of down-trips and up-trips SEPARATELY, against a Gaussian walk WITH THE SAME DRIFT and the same hourly sd on the same
    length (5 draws, median per cut), and a 30-day block-bootstrap band (t632.block_boot) on the full span;
  * EXTREME path (per bar: the extreme nearer the open, the other extreme, the close) - used ONLY for depth: the worst
    down-excursion from an hourly-close anchor (bars are exact about extremes, memory 'nevod-bars-lie-about-fills').
  Adaptation 2: Dukascopy bars often open at the previous close, and the reach_requirement rule gives NO trip when the next value
  equals the anchor. Runs of equal values are therefore compressed to their first point before the walk (the anchor is the price
  level, the trip starts at the first value that differs) - proven on a planted path in --self-test.
THE SCREEN (a SCREEN, bars lie about fills): reach = the worst down-excursion of the span in percent (the depth a buy ladder anchored
at any hourly close must survive); screen ratio = drift per year / reach - the zero-engine analogue of income/floor (a long held
with capital sized to the worst fall); net screen = net carry / reach. Reference: the FX 7-leg portfolio 0.061 a year over all eras
(T-530.1) and 2.446 on our tape (T-629.2); T-632's FX tail indices.

    python -X utf8 scripts/t637_index_passport.py --self-test
    python -X utf8 scripts/t637_index_passport.py --only US500            # the judged mini-run (prints, writes nothing)
    python -X utf8 scripts/t637_index_passport.py --write docs/reports/T637_index_passport.txt

Both halves of every span are always printed (nothing is selected, so there is no direction of a split to choose; --flip of the
ranking rule is satisfied by printing both).
table:ok - the tables are a passport of index statistics (drift, vol, swap, tail), not run results of a lever; the trades column of
the verdict-table rule has no object here (no strategy is run; the screen is a buy-and-hold arithmetic, one round trip a year).
rank:ok - nothing is selected: the indices are listed in a fixed order and no metric picks a winner.
leg:ok - no lever verdict is built; every number is per index and span, there is no pooled line.
money:ok - no withdrawal rule is modelled; the screen is drift over reach, stated as such.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t632_tail_passport as T  # noqa: E402

BARS = r"<DATA>\duka_bars\bars"
ROBO_D1 = r"<DATA>\robo_bars"
SPEC = os.path.join(ROOT, "docs", "reports", "T578_robo_symbols.json")
T632_JSON = os.path.join(ROOT, "docs", "reports", "T632_tail_passport.json")
INDICES = {"US500": ".US500Cash", "US30": ".US30Cash", "USTEC": ".USTECHCash", "DE40": ".DE40Cash", "JP225": ".JP225Cash"}
REFERENCE = {"XAUUSD": "XAUUSD"}
ROBO_FILES = {"US500": ".US500Cash_D1.parquet", "DE40": ".DE40Cash_D1.parquet"}
YEAR_S = 365.25 * 86400.0
ERAS = (("-2017", None, 2018), ("2018-2021", 2018, 2022), ("2022-", 2022, None))
NIGHTS = {"7/wk": 365, "5/wk": 261}          # the triple-swap day is not in the spec: both bounds
SWAP_MODES = {0: "DISABLED", 1: "POINTS (points per lot per night)", 2: "CURRENCY_SYMBOL", 3: "CURRENCY_MARGIN", 4: "CURRENCY_DEPOSIT",
              5: "INTEREST_CURRENT (annual percent of the current price, 360-day year)", 6: "INTEREST_OPEN", 7: "REOPEN_CURRENT",
              8: "REOPEN_BID"}
FX_REF = {"portfolio_all_eras": 0.061, "portfolio_all_eras_src": "T-530.1", "portfolio_ours": 2.446, "portfolio_ours_src": "T-629.2"}
DRAWS = 40                                    # 5 shared draws were too few for 'BELOW all' (T-637 reader, 02.11)
SEED = 637


def _sym_salt(sym: str) -> int:
    """Per-index seed offset: the controls of different indices must be independent draws, not one rescaled set."""
    return sum((i + 1) * ord(c) for i, c in enumerate(sym)) * 101
NEAR_ZERO = 2.0                               # P2: 'near zero' = net carry below +2 percent a year (fixed before any number)

CAVEATS = (
    ("DEBT T-639", "the Dukascopy H1 bars end 2022-06-30 (duka_candles_fetch END, the T-577 seam); US30, USTEC and JP225 have NO data for "
     "2022-07..2026 - USTEC's 2022 fall is cut at the June low (not back by tape end), their 2022- era is half a year; US500 and DE40 are "
     "carried past the seam by Robo's own D1 bars only"),
    ("DEBT T-639", "the triple-swap weekday (swap_rollover3days) of the index symbols is not in the spec, so the long swap is a BOUND "
     "(7/wk vs 5/wk nights), not a number"),
    ("ГРАНИЦА КОРПУСА", "the swap rates are TODAY'S (read 2026-10-09) applied to 2011-2022 prices; Robo's historical index swap is "
     "recorded nowhere (under the near-zero rates of 2012-2021 it was probably lower) - the net carry reads 'today's terms on the past's path'"),
    ("ГРАНИЦА КОРПУСА", "Dukascopy prices are not Robo prices: measured on the overlap (section 0) the median level gap is about 8 bp "
     "and the drift on common days agrees to 0.1 percent a year, but the spread column is Dukascopy's; Robo's D1 'spread' field is a "
     "bar minimum, not the trading spread"),
    ("ГРАНИЦА КОРПУСА", "index CFD dividends and the cash-index roll: US500, US30, USTEC and JP225 are PRICE indices (dividends are not "
     "in the drift), DE40 is a total-return index (they are); whether Robo credits a dividend adjustment to a long is not recorded - "
     "if it does, a held long gains roughly the dividend yield (US500 about 1.3-2 percent a year) on top of the net carry printed"),
    ("ГРАНИЦА КОРПУСА", "bars lie about fills: the screen is buy-and-hold arithmetic (drift over the worst fall), not a grid; a grid's "
     "income/floor on an index needs ticks and the engine's index-CFD handling (T-638)"),
    ("ГРАНИЦА КОРПУСА", "the tail is measured on hourly closes, T-632's FX tails on minute mids: the FX row is a cross-resolution reference; "
     "the yardstick is the drift-matched Gaussian on the same hourly length, whose own draws spread widely (section 4)"),
    ("ГРАНИЦА КОРПУСА", "one path per index, 8.75-10.78 years, halves of 4.4-5.4 years; the worst falls are 2-3 events per index "
     "(2015-16, 2018, 2020-03, 2022) shared by all five, so five indices are far fewer than five independent observations"),
    ("ГРАНИЦА КОРПУСА", "the gold reference row converts today's POINTS swap (-60) at the historical price level, so its percent cost is "
     "inflated on old years (about 19 percent a year at 2003-2022 prices against about 5.5 at a price of 4000) - reference only"),
)

PRED = {
    "P1": "p=0.75 all five indices have a positive drift over their full Dukascopy span, US500/US30/USTEC at 6-15 percent a year, DE40 and JP225 lower",
    "P2": "p=0.55 Robo's long swap costs 3-9 percent of notional a year, so net carry of a held long is near zero (< +2) or negative on >= 2 of 5",
    "P3": "p=0.60 the down-trip tail index on indices is between 0.85 and 1.3 (like FX)",
    "P4": "p=0.70 worst down-excursion: US500 > 30 percent (2020-02..03), USTEC > 35 percent (2022)",
    "P5": "p=0.55 drift / reach > 0.2 on US500 and USTEC, but below 0.2 after the long swap on at least one of them",
}


# ============================================================================== inputs
def _utc(t) -> str:
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def _day(t) -> str:
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d")


def year_start(y: int) -> int:
    return int(dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc).timestamp())


def load_bars(sym: str, bars_dir: str = BARS) -> dict:
    """Traded hourly bars of one market: time (bar open, UTC s), o/h/l/c (mid where the ask bar traded, bid otherwise), spread (ask
    close - bid close, nan without an ask bar), plus the files, metas and gaps."""
    import pandas as pd
    fb, fa = os.path.join(bars_dir, "%s_H1.parquet" % sym), os.path.join(bars_dir, "%s_ASK_H1.parquet" % sym)
    b = pd.read_parquet(fb)
    b = b[b["traded"]].sort_values("time")
    a = pd.read_parquet(fa) if os.path.exists(fa) else None
    if a is not None:
        a = a[a["traded"]][["time", "open", "high", "low", "close"]].rename(columns=lambda c: c if c == "time" else "a_" + c)
        m = b.merge(a, on="time", how="left")
    else:
        m = b.copy()
        for c in ("open", "high", "low", "close"):
            m["a_" + c] = np.nan
    has = m["a_close"].notna().to_numpy()
    out = {"sym": sym, "files": [fb, fa if a is not None else None], "time": m["time"].to_numpy(np.int64)}
    for c in ("open", "high", "low", "close"):
        bid = m[c].to_numpy(float)
        ask = m["a_" + c].to_numpy(float)
        out[c] = np.where(has, 0.5 * (bid + np.nan_to_num(ask)), bid)
    sp = m["a_close"].to_numpy(float) - m["close"].to_numpy(float)
    out["spread"] = np.where(has & (sp > 0), sp, np.nan)          # ask <= bid (Dukascopy 2011-2013 on three indices): no spread information
    out["ask_share"] = float(has.mean()) if has.size else 0.0
    metas = []
    for f in (fb, fa):
        mp = os.path.splitext(f)[0] + ".meta.json"
        if os.path.exists(mp):
            with io.open(mp, encoding="utf-8") as fh:
                metas.append(json.load(fh))
    out["metas"] = metas
    out["gaps"] = gaps_of(out["time"])
    return out


def gaps_of(t, min_days: float = 4.0) -> dict:
    """Holes between consecutive traded bars longer than `min_days` (a weekend plus a holiday is under 4 days)."""
    t = np.asarray(t, dtype=np.int64)
    d = np.diff(t) / 86400.0
    idx = np.flatnonzero(d > min_days)
    lst = sorted(((float(d[i]), int(t[i]), int(t[i + 1])) for i in idx), reverse=True)
    return {"n": int(idx.size), "longest": [{"days": round(x, 1), "from": _utc(a), "to": _utc(b)} for x, a, b in lst[:3]]}


def load_robo_d1(sym: str, robo_dir: str = ROBO_D1):
    """Robo's own daily bars (server time; time = the server day's open) as the same dict shape (spread = the bar's spread field x
    tick size, the MT5 bar records its lowest spread)."""
    import pandas as pd
    fn = ROBO_FILES.get(sym)
    if not fn or not os.path.exists(os.path.join(robo_dir, fn)):
        return None
    d = pd.read_parquet(os.path.join(robo_dir, fn)).sort_values("time")
    out = {"sym": sym, "files": [os.path.join(robo_dir, fn)], "time": d["time"].to_numpy(np.int64)}
    for c in ("open", "high", "low", "close"):
        out[c] = d[c].to_numpy(float)
    out["spread_pts"] = d["spread"].to_numpy(float)
    out["gaps"] = gaps_of(out["time"], 5.0)
    return out


def spec_terms(spec_doc: dict, name: str) -> dict:
    for s in spec_doc["symbols"]:
        if s["name"] == name:
            return {k: s.get(k) for k in ("name", "swap_mode", "swap_long", "swap_short", "trade_contract_size", "trade_tick_size",
                                           "trade_tick_value", "digits", "currency_profit", "volume_min", "margin_hedged")}
    raise KeyError(name)


def swap_cost_pct(terms: dict, side: str, nights: int, price: float = None) -> float:
    """Percent of notional a year charged to a held position (positive = a cost) under the recorded swap mode.
    mode 5: |rate| x nights / 360 (level-free); mode 1: points x tick value x nights / (price x contract) x 100."""
    rate = terms["swap_long"] if side == "long" else terms["swap_short"]
    mode = terms["swap_mode"]
    if mode == 5:
        return -rate * nights / 360.0
    if mode == 1:
        if price is None or not price > 0:
            raise ValueError("points mode needs a price level")
        point = 10.0 ** (-terms["digits"])
        money_per_night = -rate * terms["trade_tick_value"] * point / terms["trade_tick_size"]
        return money_per_night * nights / (price * terms["trade_contract_size"]) * 100.0
    raise ValueError("swap mode %s not modelled" % mode)


def swap_money_per_lot(terms: dict, side: str, nights: int, price: float) -> float:
    """Money (profit currency) a year per 1 lot held, at the price level `price`."""
    return swap_cost_pct(terms, side, nights, price) / 100.0 * price * terms["trade_contract_size"]


# ============================================================================== the walk on bars
def compress(x):
    """Indices of the first point of every run of equal values; and the map original index -> kept position."""
    x = np.asarray(x, dtype=float)
    keep = np.ones(x.size, dtype=bool)
    keep[1:] = x[1:] != x[:-1]
    kept = np.flatnonzero(keep)
    pos = np.cumsum(keep) - 1
    return kept, pos


def extreme_path(o, h, l, c) -> tuple:
    """Per bar three points: the extreme nearer the open, the other extreme, the close. Returns (path, bar index per point,
    the path index of every close)."""
    o, h, l, c = (np.asarray(v, dtype=float) for v in (o, h, l, c))
    low_first = (o - l) <= (h - o)
    p1 = np.where(low_first, l, h)
    p2 = np.where(low_first, h, l)
    path = np.column_stack([p1, p2, c]).ravel()
    bar = np.repeat(np.arange(o.size), 3)
    return path, bar, np.arange(o.size) * 3 + 2


def walk(path, anchors) -> dict:
    """t632.anchor_trips on the run-compressed path; anchors are original indices, returned 'anchor'/'end'/'trough' are original
    indices again (end = len(path) when the tape ended first)."""
    path = np.asarray(path, dtype=float)
    kept, pos = compress(path)
    xc = path[kept]
    anc = np.unique(pos[np.asarray(anchors, dtype=np.int64)])
    tr = T.anchor_trips(xc, anc)
    n = xc.size
    end_c = tr["end"]
    end = np.where(end_c >= n, path.size, kept[np.minimum(end_c, n - 1)])
    return {"anchor": kept[tr["anchor"]], "dir": tr["dir"], "end": end, "end_c": end_c, "anchor_c": tr["anchor"], "peak": tr["peak"],
            "xc": xc, "kept": kept}


def underwater(path, anchor_idx, bar_of_point, times) -> dict:
    """The REACH: the maximum drawdown from an anchor (a close) to any later extreme, max over k of (highest anchor before k - x_k),
    with no first-move rule and no 'back at the anchor' reset - the depth a buy ladder anchored at the highest close must sit through
    when its take-profit is not reached by an intrabar spike (conservative: a recovery seen only in a wick does not reset it).
    The T-632 trip rule (a down-trip starts only when the FIRST move is down and ends back at the anchor) reads shallower on sparse
    anchors - on daily bars it missed most of 2022 (17.4 vs 25 percent on Robo US500 in the mini-run) - so it is printed beside,
    never used as the reach. Also the longest spell under a previous close high (the waiting time of a buy basket)."""
    x = np.log(np.asarray(path, dtype=float))
    isa = np.zeros(x.size, dtype=bool)
    isa[np.asarray(anchor_idx, dtype=np.int64)] = True
    run = np.maximum.accumulate(np.where(isa, x, -np.inf))
    prev = np.concatenate([[-np.inf], run[:-1]])                   # the highest anchor strictly before each point
    dd = np.where(np.isfinite(prev), prev - x, -np.inf)
    k = int(np.argmax(dd))
    if not dd[k] > 0:
        return None
    lvl = prev[k]
    a = int(np.flatnonzero(isa[:k] & (x[:k] == lvl))[-1])
    back = np.flatnonzero(x[k:] >= lvl)
    b = k + int(back[0]) if back.size else None
    at = times[bar_of_point[a]] + 3600
    tt = times[bar_of_point[k]]
    last_t = times[-1] + 3600
    bt = times[bar_of_point[b]] if b is not None else None
    # spells under water: between consecutive points at or above the previous anchor high
    above = np.flatnonzero(x >= prev)
    marks = np.concatenate([[0], above, [x.size - 1]])
    mt = np.array([times[bar_of_point[i]] for i in marks.tolist()], dtype=np.int64)
    mt[-1] = last_t
    j = int(np.argmax(np.diff(mt)))
    s0, s1 = int(marks[j]), int(marks[j + 1])
    sd = float(dd[s0 + 1:s1 + 1].max()) if s1 > s0 else 0.0
    return {"depth_pct": round(100.0 * (1.0 - math.exp(-float(dd[k]))), 2), "anchor": _utc(at), "trough": _utc(tt),
            "back": _utc(bt) if b is not None else "not back by tape end", "days_to_trough": round((tt - at) / 86400.0, 1),
            "days_to_back": round(((bt if b is not None else last_t) - at) / 86400.0, 1), "closed": b is not None,
            "longest_days": round((mt[j + 1] - mt[j]) / 86400.0, 1), "longest_from": _utc(mt[j]),
            "longest_depth_pct": round(100.0 * (1.0 - math.exp(-max(sd, 0.0))), 2)}


def worst_down(tr: dict, bar_of_point, times) -> dict:
    """The deepest down-trip: depth in percent (from the log peak), anchor (close time), trough and return times, days."""
    sel = np.flatnonzero(tr["dir"] < 0)
    if sel.size == 0:
        return None
    i = sel[np.argmax(tr["peak"][sel])]
    a_c, e_c = int(tr["anchor_c"][i]), int(tr["end_c"][i])
    xc = tr["xc"]
    seg_end = min(e_c, xc.size - 1)
    tro_c = a_c + 1 + int(np.argmin(xc[a_c + 1:seg_end + 1]))
    kept = tr["kept"]
    tb = times[bar_of_point[kept[a_c]]] + 3600
    trough_t = times[bar_of_point[kept[tro_c]]]
    closed = e_c < xc.size
    end_t = times[bar_of_point[kept[e_c]]] if closed else None
    last_t = times[-1] + 3600
    # the longest down trip in time (any depth): the waiting time of a buy ladder
    dur = []
    for j in sel.tolist():
        e = int(tr["end_c"][j])
        et = times[bar_of_point[kept[e]]] if e < xc.size else last_t
        dur.append((et - (times[bar_of_point[kept[int(tr["anchor_c"][j])]]] + 3600), j))
    dmax, jmax = max(dur)
    return {"depth_pct": round(100.0 * (1.0 - math.exp(-float(tr["peak"][i]))), 2), "anchor": _utc(tb), "trough": _utc(trough_t),
            "back": _utc(end_t) if closed else "not back by tape end", "days_to_trough": round((trough_t - tb) / 86400.0, 1),
            "days_to_back": round(((end_t if closed else last_t) - tb) / 86400.0, 1), "closed": bool(closed),
            "longest_down_days": round(dmax / 86400.0, 1),
            "longest_down_from": _utc(times[bar_of_point[kept[int(tr["anchor_c"][jmax])]]] + 3600),
            "longest_down_depth_pct": round(100.0 * (1.0 - math.exp(-float(tr["peak"][jmax]))), 2)}


def gauss_path(mu: float, sd: float, n: int, x0: float, rng) -> np.ndarray:
    return x0 + np.concatenate([[0.0], np.cumsum(rng.normal(mu, sd, n - 1))])


def side_hill(tr: dict, side_dir: int) -> dict:
    pk = tr["peak"][tr["dir"] == side_dir]
    h = T.hill(pk)
    return {"trips": int(pk.size), "hill": h, "alpha_med": T.alpha_med(h), "span": T.alpha_span(h)}


def tail(close, times, boot: bool = True, seed: int = SEED, draws: int = DRAWS) -> dict:
    """Down- and up-trip Hill on the hourly-close path, the Gaussian control WITH THE SAME DRIFT, the block band."""
    x = np.log(np.asarray(close, dtype=float))
    r = np.diff(x)
    mu, sd = float(r.mean()), float(r.std())
    anchors = np.arange(x.size)
    tr = walk(x, anchors)
    out = {"mu_per_bar": mu, "sd_per_bar": sd, "bars": int(x.size)}
    rng = np.random.default_rng(seed)
    ctl = {"down": [], "up": []}
    for _ in range(draws):
        g = walk(gauss_path(mu, sd, x.size, x[0], rng), anchors)
        ctl["down"].append(side_hill(g, -1))
        ctl["up"].append(side_hill(g, 1))
    for side, d in (("down", -1), ("up", 1)):
        real = side_hill(tr, d)
        gm = [c["alpha_med"] for c in ctl[side] if c["alpha_med"] is not None]
        real["gauss_alpha_med"] = round(float(np.median(gm)), 3) if gm else None
        real["gauss_range"] = (round(min(gm), 3), round(max(gm), 3)) if gm else None
        real["gauss_trips"] = int(np.median([c["trips"] for c in ctl[side]]))
        real["vs_gauss"] = ("-" if not gm or real["alpha_med"] is None else "ABOVE all" if real["alpha_med"] > max(gm)
                            else "BELOW all" if real["alpha_med"] < min(gm) else "inside")
        if boot:
            sel = tr["dir"] == d
            ep = (np.asarray(times)[tr["anchor"][sel]] // 60).astype(np.int64)
            real["band"] = T.block_boot(tr["peak"][sel], ep, seed=seed).get("alpha_med")
        out[side] = real
    return out


# ============================================================================== statistics of a slice
def drift_stats(t, c) -> dict:
    t = np.asarray(t, dtype=np.int64)
    c = np.asarray(c, dtype=float)
    years = (t[-1] - t[0]) / YEAR_S
    lr = np.diff(np.log(c))
    drift = (math.log(c[-1]) - math.log(c[0])) / years if years > 0 else float("nan")
    return {"years": round(years, 3), "drift_pct": 100.0 * drift, "cagr_pct": 100.0 * (math.exp(drift) - 1.0) if years > 0 else None,
            "vol_pct": 100.0 * math.sqrt(float((lr ** 2).sum()) / years) if years > 0 else None,
            "level_mean": float(c.mean()), "first": _utc(t[0]), "last": _utc(t[-1])}


def spread_bp(bars: dict, sl) -> float:
    s = bars["spread"][sl]
    mid = bars["close"][sl]
    ok = np.isfinite(s)
    return float(np.median(s[ok] / mid[ok]) * 1e4) if ok.any() else None


def carry(ds: dict, sp_bp, terms: dict) -> dict:
    """Swap cost (long/short, both night bounds) and the net carry of a held long and short, percent a year."""
    lvl = ds["level_mean"]
    out = {}
    for nk, nn in NIGHTS.items():
        lc = swap_cost_pct(terms, "long", nn, lvl)
        sc = swap_cost_pct(terms, "short", nn, lvl)
        turn = (sp_bp or 0.0) / 100.0
        out[nk] = {"long_cost": lc, "short_cost": sc, "net_long": ds["drift_pct"] - lc - turn, "net_short": -ds["drift_pct"] - sc - turn,
                   "long_money_per_lot": swap_money_per_lot(terms, "long", nn, lvl)}
    return out


def slice_block(bars: dict, sl, terms: dict, do_tail: bool, boot: bool, seed: int) -> dict:
    t = bars["time"][sl]
    ds = drift_stats(t, bars["close"][sl])
    sp = spread_bp(bars, sl) if "spread" in bars else None
    out = {"stats": ds, "spread_bp": sp, "carry": carry(ds, sp, terms)}
    path, bop, cidx = extreme_path(bars["open"][sl], bars["high"][sl], bars["low"][sl], bars["close"][sl])
    tr = walk(np.log(path), cidx)
    out["trip_worst"] = worst_down(tr, bop, t)
    out["worst"] = underwater(path, cidx, bop, t)
    reach = out["worst"]["depth_pct"] if out["worst"] else None
    out["reach_pct"] = reach
    out["screen"] = {"ratio": ds["drift_pct"] / reach if reach else None,
                     "net": {nk: out["carry"][nk]["net_long"] / reach if reach else None for nk in NIGHTS}}
    if do_tail:
        out["tail"] = tail(bars["close"][sl], t, boot=boot, seed=seed)
    return out


def years_table(bars: dict, terms: dict) -> list:
    t = bars["time"]
    rows = []
    for y in range(int(_utc(t[0])[:4]), int(_utc(t[-1])[:4]) + 1):
        idx = np.flatnonzero((t >= year_start(y)) & (t < year_start(y + 1)))
        if idx.size < 50:
            continue
        sl = slice(idx[0], idx[-1] + 1)
        tt, cc = t[sl], bars["close"][sl]
        cover = (tt[-1] - tt[0]) / YEAR_S
        ret = 100.0 * (math.log(cc[-1]) - math.log(cc[0]))
        lr = np.diff(np.log(cc))
        sp = spread_bp(bars, sl) if "spread" in bars else None
        lvl = float(cc.mean())
        c7 = swap_cost_pct(terms, "long", NIGHTS["7/wk"], lvl) * cover
        c5 = swap_cost_pct(terms, "long", NIGHTS["5/wk"], lvl) * cover
        rows.append({"year": y, "cover": round(cover, 2), "ret_pct": ret, "vol_pct": 100.0 * math.sqrt(float((lr ** 2).sum()) / cover) if cover > 0 else None,
                     "spread_bp": sp, "level": lvl, "long_swap_7": c7, "long_swap_5": c5,
                     "net_7": ret - c7 - (sp or 0.0) / 100.0, "net_5": ret - c5 - (sp or 0.0) / 100.0,
                     "long_money_per_lot_7": swap_money_per_lot(terms, "long", NIGHTS["7/wk"], lvl)})
    return rows


def era_slices(t) -> list:
    out = []
    for name, y0, y1 in ERAS:
        lo = year_start(y0) if y0 else -1
        hi = year_start(y1) if y1 else 1 << 62
        idx = np.flatnonzero((t >= lo) & (t < hi))
        if idx.size >= 200:
            out.append((name, slice(idx[0], idx[-1] + 1)))
    return out


def halves(t) -> list:
    mid = t[0] + (t[-1] - t[0]) // 2
    k = int(np.searchsorted(t, mid))
    return [("half A", slice(0, k)), ("half B", slice(k, t.size))]


def overlap_check(duka: dict, robo: dict) -> dict:
    """Robo D1 close of server day d against the last Dukascopy traded close on UTC date d (both near the cash close); the median
    absolute log difference in bp and the drift of both over the common days."""
    dd = {}
    for t, c in zip(duka["time"].tolist(), duka["close"].tolist()):
        dd[_day(t)] = c
    pairs = [(t, c, dd[_day(t)]) for t, c in zip(robo["time"].tolist(), robo["close"].tolist()) if _day(t) in dd]
    if len(pairs) < 50:
        return None
    rt = np.array([p[0] for p in pairs])
    rc = np.array([p[1] for p in pairs])
    dc = np.array([p[2] for p in pairs])
    diff = np.log(rc / dc) * 1e4
    yrs = (rt[-1] - rt[0]) / YEAR_S
    return {"days": len(pairs), "from": _day(rt[0]), "to": _day(rt[-1]), "median_abs_bp": float(np.median(np.abs(diff))),
            "median_bp": float(np.median(diff)), "p95_abs_bp": float(np.percentile(np.abs(diff), 95)),
            "drift_robo_pct": 100.0 * math.log(rc[-1] / rc[0]) / yrs, "drift_duka_pct": 100.0 * math.log(dc[-1] / dc[0]) / yrs}


def robo_block(robo: dict, terms: dict) -> dict:
    t = robo["time"]
    out = {"span": slice_robo(robo, slice(0, t.size), terms)}
    idx = np.flatnonzero(t >= year_start(2022))
    out["2022-"] = slice_robo(robo, slice(idx[0], t.size), terms)
    idx = np.flatnonzero(t >= year_start(2022) + 181 * 86400)
    out["2022-07-"] = slice_robo(robo, slice(idx[0], t.size), terms)
    pts = robo["spread_pts"]
    out["spread_field_pts_median"] = float(np.median(pts[pts > 0])) if (pts > 0).any() else None
    out["spread_bp"] = (out["spread_field_pts_median"] or 0.0) * terms["trade_tick_size"] / float(np.median(robo["close"])) * 1e4
    out["gaps"] = robo["gaps"]
    return out


def slice_robo(robo: dict, sl, terms: dict) -> dict:
    t = robo["time"][sl]
    ds = drift_stats(t, robo["close"][sl])
    ds["vol_pct"] = None                    # daily bars: the hourly realized vol is not comparable, not printed
    path, bop, cidx = extreme_path(robo["open"][sl], robo["high"][sl], robo["low"][sl], robo["close"][sl])
    tr = walk(np.log(path), cidx)
    tw = worst_down(tr, bop, t + 86400 - 3600)          # anchor = the day's close
    w = underwater(path, cidx, bop, t + 86400 - 3600)
    reach = w["depth_pct"] if w else None
    cr = carry(ds, None, terms)
    return {"stats": ds, "worst": w, "trip_worst": tw, "reach_pct": reach, "carry": cr,
            "screen": {"ratio": ds["drift_pct"] / reach if reach else None, "net": {nk: cr[nk]["net_long"] / reach if reach else None for nk in NIGHTS}}}


# ============================================================================== one market
def passport(sym: str, robo_name: str, spec_doc: dict, bars_dir: str = BARS, robo_dir: str = ROBO_D1, log=print) -> dict:
    t0 = time.time()
    terms = spec_terms(spec_doc, robo_name)
    bars = load_bars(sym, bars_dir)
    t = bars["time"]
    out = {"sym": sym, "robo": robo_name, "terms": terms, "files": bars["files"], "ask_share": bars["ask_share"],
           "metas": [{k: m.get(k) for k in ("feed", "side", "months", "absent_months", "rows", "traded_rows", "bad_files")} for m in bars["metas"]],
           "gaps": bars["gaps"], "bars": int(t.size)}
    out["span"] = slice_block(bars, slice(0, t.size), terms, True, True, SEED + _sym_salt(sym))
    log("[T-637] %s span %s .. %s: drift %+.2f %%/yr, vol %.1f, swap long %.2f..%.2f %%/yr (mode %s) - %.0f s" % (
        sym, out["span"]["stats"]["first"], out["span"]["stats"]["last"], out["span"]["stats"]["drift_pct"], out["span"]["stats"]["vol_pct"],
        out["span"]["carry"]["5/wk"]["long_cost"], out["span"]["carry"]["7/wk"]["long_cost"], terms["swap_mode"], time.time() - t0))
    out["halves"] = {nm: slice_block(bars, sl, terms, True, False, SEED + _sym_salt(sym) + 1 + i) for i, (nm, sl) in enumerate(halves(t))}
    out["eras"] = {nm: slice_block(bars, sl, terms, False, False, SEED + _sym_salt(sym)) for nm, sl in era_slices(t)}
    out["years"] = years_table(bars, terms)
    robo = load_robo_d1(sym, robo_dir)
    if robo is not None:
        out["robo_d1"] = robo_block(robo, terms)
        out["robo_d1"]["files"] = robo["files"]
        out["robo_d1"]["overlap"] = overlap_check(bars, robo)
    log("[T-637] %s done in %.0f s" % (sym, time.time() - t0))
    return out


def fx_reference(path: str = T632_JSON) -> dict:
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    real = [c["real"]["alpha_med"] for c in d["cells"].values() if c.get("real", {}).get("alpha_med") is not None]
    gauss = [c["gauss"]["alpha_med"] for c in d["cells"].values() if c.get("gauss", {}).get("alpha_med") is not None]
    return {"cells": len(real), "real_min": min(real), "real_med": float(np.median(real)), "real_max": max(real),
            "gauss_min": min(gauss), "gauss_med": float(np.median(gauss)), "gauss_max": max(gauss)}


# ============================================================================== predictions
def score(P: dict) -> list:
    """HIT / MISS per registered prediction, with the numbers. P = {sym: passport}."""
    idx = [s for s in INDICES if s in P]
    dr = {s: P[s]["span"]["stats"]["drift_pct"] for s in idx}
    out = []
    us = [s for s in ("US500", "US30", "USTEC") if s in dr]
    other = [s for s in ("DE40", "JP225") if s in dr]
    ok1 = (all(dr[s] > 0 for s in idx) and all(6.0 <= dr[s] <= 15.0 for s in us)
           and (not other or not us or max(dr[s] for s in other) < min(dr[s] for s in us)))
    out.append(("P1", "HIT" if ok1 else "MISS", "drift log %%/yr: %s" % ", ".join("%s %+.2f" % (s, dr[s]) for s in idx)))
    lc = {nk: [P[s]["span"]["carry"][nk]["long_cost"] for s in idx] for nk in NIGHTS}
    in_band = all(3.0 <= v <= 9.0 for nk in NIGHTS for v in lc[nk])
    nz = {nk: [s for s in idx if P[s]["span"]["carry"][nk]["net_long"] < NEAR_ZERO] for nk in NIGHTS}
    ok2 = {nk: in_band and len(nz[nk]) >= 2 for nk in NIGHTS}
    v2 = "HIT" if all(ok2.values()) else "MISS" if not any(ok2.values()) else "HIT at 7/wk only" if ok2["7/wk"] else "HIT at 5/wk only"
    out.append(("P2", v2, "long swap %.2f..%.2f %%/yr (5/wk..7/wk); net long < +%.0f: 7/wk %s, 5/wk %s" % (
        min(lc["5/wk"]), max(lc["7/wk"]), NEAR_ZERO, ",".join(nz["7/wk"]) or "none", ",".join(nz["5/wk"]) or "none")))
    am = {s: P[s]["span"]["tail"]["down"]["alpha_med"] for s in idx}
    ok3 = all(a is not None and 0.85 <= a <= 1.3 for a in am.values())
    out.append(("P3", "HIT" if ok3 else "MISS", "down-trip alpha_med: %s" % ", ".join("%s %s" % (s, T._f(a)) for s, a in am.items())))
    w = {s: P[s]["span"]["worst"] for s in ("US500", "USTEC") if s in P}
    ok4 = "US500" in w and "USTEC" in w and w["US500"]["depth_pct"] > 30.0 and w["USTEC"]["depth_pct"] > 35.0
    out.append(("P4", "HIT" if ok4 else "MISS", "; ".join("%s %.1f %% from %s, trough %s, back %s" % (s, v["depth_pct"], v["anchor"][:10], v["trough"][:10], v["back"][:10]) for s, v in w.items())))
    sr = {s: P[s]["span"]["screen"] for s in ("US500", "USTEC") if s in P}
    ok5 = {nk: len(sr) == 2 and all(v["ratio"] > 0.2 for v in sr.values()) and any(v["net"][nk] < 0.2 for v in sr.values()) for nk in NIGHTS}
    v5 = "HIT" if all(ok5.values()) else "MISS" if not any(ok5.values()) else "HIT at %s only" % [k for k in NIGHTS if ok5[k]][0]
    out.append(("P5", v5, "; ".join("%s gross %.3f, net 7/wk %.3f, 5/wk %.3f" % (s, v["ratio"], v["net"]["7/wk"], v["net"]["5/wk"]) for s, v in sr.items())))
    return out


# ============================================================================== report
def _p(v, spec="%+.2f"):
    return "-" if v is None else spec % v


def render(P: dict, fx: dict, now: str) -> str:
    L = []
    syms = [s for s in list(INDICES) + list(REFERENCE) if s in P]
    L.append("T-637 INDEX PASSPORT ON ROBO: DRIFT, TAIL, CARRY OF THE FIVE CASH INDICES (zero engine, no download)")
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t637_index_passport.py --write docs/reports/T637_index_passport.txt, %s; Dukascopy H1 bars "
             "D:/Nevod_duka_bars/bars/<SYM>_H1.parquet + <SYM>_ASK_H1.parquet (traded rows, mid of bid and ask; built for T-577 by "
             "scripts/duka_candles_fetch.py, END 2022-06 by design); Robo D1 bars D:/Nevod_robo_bars/.US500Cash_D1.parquet and "
             ".DE40Cash_D1.parquet (T-578 export 2026-10-09); Robo spec docs/reports/T578_robo_symbols.json (read 2026-10-09); "
             "trip walk and Hill = scripts/t632_tail_passport.py (anchor_trips, hill, block_boot) on log prices; FX reference = "
             "docs/reports/T632_tail_passport.json, T-530.1, T-629.2." % now)
    L.append("")
    L.append("0. INPUTS: files, span, gaps (traded hourly bars; a hole = more than 4 days between traded bars)")
    for s in syms:
        p = P[s]
        bm = p["metas"][0] if p["metas"] else {}
        L.append("  %-6s %s  bars %d, ask bar on %.1f %% of them; span %s .. %s (%.2f y); absent months (BID meta) %s; holes > 4 d: %d%s" % (
            s, os.path.basename(p["files"][0]), p["bars"], 100.0 * p["ask_share"], p["span"]["stats"]["first"], p["span"]["stats"]["last"],
            p["span"]["stats"]["years"], len(bm.get("absent_months") or []), p["gaps"]["n"],
            (", longest " + "; ".join("%s d %s..%s" % (g["days"], g["from"][:10], g["to"][:10]) for g in p["gaps"]["longest"][:2])) if p["gaps"]["n"] else ""))
        if "robo_d1" in p:
            r = p["robo_d1"]
            ov = r["overlap"]
            L.append("         Robo D1 %s: %s .. %s, holes > 5 d: %d; level check on %d common days %s..%s: median |Robo - Duka| %.1f bp "
                     "(signed %+.1f, p95 %.1f); drift on the common days Robo %+.2f vs Dukascopy %+.2f %%/yr" % (
                         os.path.basename(r["files"][0]), r["span"]["stats"]["first"][:10], r["span"]["stats"]["last"][:10], r["gaps"]["n"],
                         ov["days"], ov["from"], ov["to"], ov["median_abs_bp"], ov["median_bp"], ov["p95_abs_bp"], ov["drift_robo_pct"], ov["drift_duka_pct"]))
    L.append("")
    L.append("1. THE SWAP MODE (source: docs/reports/T578_robo_symbols.json, fields swap_mode / swap_long / swap_short, read from the "
             "terminal's symbol_info 2026-10-09 by scripts/t578_robo_census.py)")
    for s in syms:
        tm = P[s]["terms"]
        L.append("  %-6s %-12s swap_mode %d = %s; swap_long %s, swap_short %s; contract %s, tick %s, profit currency %s" % (
            s, tm["name"], tm["swap_mode"], SWAP_MODES.get(tm["swap_mode"], "?"), tm["swap_long"], tm["swap_short"], tm["trade_contract_size"],
            tm["trade_tick_size"], tm["currency_profit"]))
    L.append("  mode 5 (MT5 SYMBOL_SWAP_MODE_INTEREST_CURRENT): cost = |rate| x nights / 360 of the CURRENT price, level-free. The triple-swap")
    L.append("  weekday (swap_3days) was NOT read into the spec, so nights a year are bounded: 7/wk = 365 (a triple day) and 5/wk = 261 (none).")
    L.append("  -8.6 -> %.2f (7/wk) or %.2f (5/wk) percent a year; -7.2 -> %.2f or %.2f; short -1.8 -> %.2f or %.2f (shorts PAY too)." % (
        8.6 * 365 / 360, 8.6 * 261 / 360, 7.2 * 365 / 360, 7.2 * 261 / 360, 1.8 * 365 / 360, 1.8 * 261 / 360))
    L.append("  Had -8.6 been POINTS (mode 1, it is not): 0.86 index points a night per 1-contract lot = %.1f %% a year at US500 2000 and %.1f %% at 4000." % (
        0.86 * 365 / 2000 * 100, 0.86 * 365 / 4000 * 100))
    L.append("")
    L.append("2. THE PASSPORT PER INDEX AND SPAN (drift = log return per year; vol = hourly realized; spread = median ask-bid close, bp;")
    L.append("   swap = long / short cost %/yr at 7/wk (5/wk in brackets); net long = drift - long swap - one round-trip spread a year;")
    L.append("   reach = worst down-excursion from an hourly-close anchor (extreme path); screen = drift / reach, net = net long / reach)")
    hdr = "%-6s %-10s %5s %8s %6s %6s %15s %6s %16s %7s %7s %14s" % ("index", "span", "years", "drift", "vol", "sprd", "long swap", "short", "net long", "reach", "screen", "net screen")
    L.append(hdr)
    for s in syms:
        p = P[s]
        blocks = [("full", p["span"])] + list(p["halves"].items()) + list(p["eras"].items())
        if "robo_d1" in p:
            blocks += [("Robo D1", p["robo_d1"]["span"]), ("Robo 2022-", p["robo_d1"]["2022-"]), ("Robo 22-07-", p["robo_d1"]["2022-07-"])]
        for nm, b in blocks:
            st, c7, c5 = b["stats"], b["carry"]["7/wk"], b["carry"]["5/wk"]
            L.append("%-6s %-10s %5.2f %+8.2f %6s %6s %6.2f (%5.2f) %6.2f %+7.2f (%+6.2f) %7s %7s %6s (%5s)" % (
                s, nm, st["years"], st["drift_pct"], _p(st["vol_pct"], "%.1f"), _p(b.get("spread_bp"), "%.1f"), c7["long_cost"], c5["long_cost"],
                c7["short_cost"], c7["net_long"], c5["net_long"], _p(b["reach_pct"], "%.1f"), _p(b["screen"]["ratio"], "%.3f"),
                _p(b["screen"]["net"]["7/wk"], "%.3f"), _p(b["screen"]["net"]["5/wk"], "%.3f")))
    L.append("  FX reference (income/floor of real runs, not a screen): the 7-leg portfolio %.3f a year over all eras (%s), %.3f on our tape (%s)." % (
        FX_REF["portfolio_all_eras"], FX_REF["portfolio_all_eras_src"], FX_REF["portfolio_ours"], FX_REF["portfolio_ours_src"]))
    L.append("  Robo D1 rows: Robo's own daily bars (2022- and 2022-07- go past the Dukascopy seam); no spread column there (the D1 'spread'")
    L.append("  field, the bar's lowest spread: %s), reach from the daily close anchors (daily extremes)." % "; ".join(
        "%s median %.0f pts = %.2f bp" % (s, P[s]["robo_d1"]["spread_field_pts_median"], P[s]["robo_d1"]["spread_bp"]) for s in syms if "robo_d1" in P[s]))
    L.append("")
    L.append("3. THE WORST DOWN-EXCURSION = THE REACH (the maximum drawdown from an hourly close to any later bar extreme, no first-move rule;")
    L.append("   Robo D1 rows from a daily close), 'back' = first price at or above that close again; the longest spell under a previous close")
    L.append("   high (a buy basket's waiting time) with its depth; the T-632 first-move trip worst for reference (it can only read shallower)")
    for s in syms:
        p = P[s]
        blocks = [("full", p["span"])] + list(p["halves"].items())
        if "robo_d1" in p:
            blocks += [("Robo D1", p["robo_d1"]["span"]), ("Robo 22-07-", p["robo_d1"]["2022-07-"])]
        for nm, b in blocks:
            w, tw = b["worst"], b["trip_worst"]
            L.append("  %-6s %-11s reach %5.1f %% anchor %s trough %s (%.0f d) back %s (%.0f d) | longest under a close high %.0f d from %s (depth %.1f %%) | T-632 trip worst %.1f %%" % (
                s, nm, w["depth_pct"], w["anchor"], w["trough"], w["days_to_trough"], w["back"], w["days_to_back"], w["longest_days"],
                w["longest_from"][:10], w["longest_depth_pct"], tw["depth_pct"] if tw else float("nan")))
    L.append("")
    L.append("4. THE TAIL (T-632 definitions on the hourly-CLOSE path: every close an anchor, trip ends back at the anchor; Hill top 1/2/5 %,")
    L.append("   alpha_med = median over cuts; g = Gaussian walk WITH THE SAME DRIFT and hourly sd, same length, median of %d draws; band = 30-day" % DRAWS)
    L.append("   block bootstrap 5-95 of alpha_med on the full span). A buy ladder lives on the DOWN side.")
    L.append("%-6s %-7s %-5s %6s %6s %6s %6s %6s %16s %8s %-17s %-10s" % ("index", "span", "side", "trips", "a1%", "a2%", "a5%", "a_med", "band", "g_med", "g draws", "vs gauss"))
    for s in syms:
        p = P[s]
        for nm, b in [("full", p["span"])] + list(p["halves"].items()):
            for side in ("down", "up"):
                x = b["tail"][side]
                h = x["hill"]
                band = x.get("band")
                L.append("%-6s %-7s %-5s %6d %6s %6s %6s %6s %16s %8s %-17s %-10s" % (
                    s, nm, side, x["trips"], T._f(h.get("0.01", {}).get("alpha")), T._f(h.get("0.02", {}).get("alpha")), T._f(h.get("0.05", {}).get("alpha")),
                    T._f(x["alpha_med"]), ("[%.2f, %.2f]" % tuple(band)) if band else "-", T._f(x["gauss_alpha_med"]),
                    ("[%.2f, %.2f]" % x["gauss_range"]) if x["gauss_range"] else "-", x["vs_gauss"]))
    if fx:
        L.append("  FX reference (T-632, minute path, both sides pooled, 21 leg-era cells): real alpha_med %.2f / %.2f / %.2f (min / median / max), "
                 "its Gaussian control %.2f / %.2f / %.2f." % (fx["real_min"], fx["real_med"], fx["real_max"], fx["gauss_min"], fx["gauss_med"], fx["gauss_max"]))
    L.append("")
    L.append("5. PER CALENDAR YEAR (ret = log return over the covered part of the year, NOT annualised; swap = long cost over the same part;")
    L.append("   money = long swap a year per 1 lot at the year's mean level, profit currency, 7/wk)")
    L.append("%-6s %4s %5s %8s %6s %6s %9s %7s %7s %8s %8s %10s" % ("index", "year", "cover", "ret", "vol", "sprd", "level", "swap7", "swap5", "net7", "net5", "money/lot"))
    for s in syms:
        for r in P[s]["years"]:
            L.append("%-6s %4d %5.2f %+8.2f %6s %6s %9.1f %7.2f %7.2f %+8.2f %+8.2f %10.0f" % (
                s, r["year"], r["cover"], r["ret_pct"], _p(r["vol_pct"], "%.1f"), _p(r["spread_bp"], "%.1f"), r["level"], r["long_swap_7"], r["long_swap_5"],
                r["net_7"], r["net_5"], r["long_money_per_lot_7"]))
    L.append("")
    L.append("6. PREDICTIONS (predict_1102, registered 02.11 about 21:50 before any number; 'near zero' fixed at net < +%.0f %%/yr before the run)" % NEAR_ZERO)
    for pid, v, why in score(P):
        L.append("  %s %-16s %s" % (pid, v, why))
        L.append("     (%s)" % PRED[pid])
    L.append("")
    L.append("7. CAVEATS, each with its kind (a DEBT names the task that owns its re-run; ГРАНИЦА КОРПУСА = no run can cure it)")
    for kind, text in CAVEATS:
        L.append("  * %s: %s" % (kind, text))
    L.append("")
    return "\n".join(L)


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, slice):
        return [o.start, o.stop]
    raise TypeError(type(o))


# ============================================================================== self-test
def self_test() -> int:
    import tempfile
    import pandas as pd
    fails = []

    def check(ok, msg):
        print(("ok   " if ok else "FAIL ") + msg)
        if not ok:
            fails.append(msg)

    rng = np.random.default_rng(1)
    # 1. drift recovery: exact on a deterministic exponential path, within 3 standard errors on a noisy drifted walk
    hours = np.arange(0, 20 * 8766) * 3600 + year_start(2000)
    det = 100.0 * np.exp(0.08 * (hours - hours[0]) / YEAR_S)
    ds = drift_stats(hours, det)
    check(abs(ds["drift_pct"] - 8.0) < 1e-6, "drift_stats: an exp(0.08 t) path reads drift 8.000 %%/yr (got %.6f)" % ds["drift_pct"])
    mu, sd = 0.10 / 8766, 0.0005
    walkx = np.log(100.0) + np.concatenate([[0.0], np.cumsum(rng.normal(mu, sd, hours.size - 1))])
    ds = drift_stats(hours, np.exp(walkx))
    se = 100.0 * sd * math.sqrt(8766) / math.sqrt(20)
    check(abs(ds["drift_pct"] - 10.0) < 3 * se, "drift recovery on a simulated walk drifted 10 %%/yr: %.2f within 3 se (%.2f)" % (ds["drift_pct"], 3 * se))
    check(abs(ds["vol_pct"] - 100.0 * sd * math.sqrt(8766)) < 0.5, "realized vol of the same walk %.2f vs planted %.2f" % (ds["vol_pct"], 100 * sd * math.sqrt(8766)))
    # 2. Hill on Pareto(1.5)
    par = (1.0 - rng.random(60000)) ** (-1.0 / 1.5)
    am = T.alpha_med(T.hill(par))
    check(abs(am - 1.5) < 0.15, "Hill reads a Pareto(1.5) sample at %.3f" % am)
    # 3. a planted down-excursion on an up-drifting path, with flat runs (open = previous close) that the compression must survive
    n = 3000
    c = 1000.0 * np.exp(0.0001 * np.arange(n))
    c[1000:1101] = c[1000] * np.exp(np.linspace(0.0, math.log(0.7), 101))           # a 30 % fall over 100 hours
    rec = np.flatnonzero(np.arange(n) > 1100)
    c[rec] = np.minimum(c[1100] * np.exp(0.003 * (rec - 1100)), 1000.0 * np.exp(0.0001 * rec) * 1.0)
    o = np.concatenate([[c[0]], c[:-1]])                                               # the bar opens at the previous close
    hgh = np.maximum(o, c)
    low = np.minimum(o, c)
    low[1050] = c[1100] * 0.9                                                          # a wick inside the fall, below the closes' bottom: the extreme path must see it
    tt = year_start(2010) + np.arange(n) * 3600
    path, bop, cidx = extreme_path(o, hgh, low, c)
    tr = walk(np.log(path), cidx)
    w = worst_down(tr, bop, tt)
    first_back = int(np.flatnonzero((np.arange(n) > 1001) & (hgh >= c[1000]))[0])     # bar 1001 opens AT the anchor (compressed away)
    expect = 100.0 * (1.0 - float(low[1001:first_back + 1].min()) / c[1000])
    check(w is not None and abs(w["depth_pct"] - expect) < 1e-6, "planted fall: worst down-excursion %.4f %% = the planted depth %.4f %% (wick included)" % (
        w["depth_pct"] if w else -1, expect))
    check(w["anchor"] == _utc(tt[1000] + 3600) and w["trough"] == _utc(tt[1050]) and w["back"] == _utc(tt[first_back]),
          "planted fall: anchor %s, trough %s, back %s (the planted hours)" % (w["anchor"], w["trough"], w["back"]))
    u = underwater(path, cidx, bop, tt)
    check(u is not None and abs(u["depth_pct"] - expect) < 1e-6 and u["anchor"] == w["anchor"] and u["back"] == w["back"],
          "planted fall: the buy-side underwater depth %.4f %% and its dates equal the trip's here (the first move was down)" % u["depth_pct"])
    # underwater = brute force over every anchor (fall below it before price is back at it, first move ignored), on random bars
    rb = np.random.default_rng(7)
    cc = 100.0 * np.exp(np.cumsum(rb.normal(0, 0.01, 400)))
    oo = np.concatenate([[cc[0]], cc[:-1]]) * np.exp(rb.normal(0, 0.002, 400))
    hh = np.maximum(oo, cc) * np.exp(np.abs(rb.normal(0, 0.004, 400)))
    ll = np.minimum(oo, cc) * np.exp(-np.abs(rb.normal(0, 0.004, 400)))
    pth, bp2, ci2 = extreme_path(oo, hh, ll, cc)
    brute = max(1.0 - pth[i + 1:].min() / pth[i] for i in ci2.tolist() if i + 1 < pth.size)
    u2 = underwater(pth, ci2, bp2, year_start(2010) + np.arange(400) * 3600)
    t2 = worst_down(walk(np.log(pth), ci2), bp2, year_start(2010) + np.arange(400) * 3600)
    check(abs(u2["depth_pct"] - 100.0 * brute) < 0.006 and u2["depth_pct"] >= t2["depth_pct"],
          "reach = brute-force max drawdown from any close to any later point on random bars (%.4f vs %.4f %%) and >= the T-632 first-move trip worst %.4f %%" % (
              u2["depth_pct"], 100.0 * brute, t2["depth_pct"]))
    raw = T.anchor_trips(np.log(path), cidx)
    k_raw = raw["anchor"].size
    check(k_raw < tr["anchor"].size, "compression adds the trips the equal-next rule drops: %d raw vs %d compressed" % (k_raw, tr["anchor"].size))
    # 4. a Gaussian walk with drift: the control has the asked drift; down-trips of a drifted walk come back more (alpha_down > alpha_up)
    g = gauss_path(2e-4, 0.002, 200000, 0.0, np.random.default_rng(3))
    check(abs(np.diff(g).mean() - 2e-4) < 3 * 0.002 / math.sqrt(200000), "gauss_path keeps the drift: %.2e" % np.diff(g).mean())
    ad = side_hill(walk(g, np.arange(g.size)), -1)["alpha_med"]
    f0 = gauss_path(0.0, 0.002, 200000, 0.0, np.random.default_rng(3))
    h0 = side_hill(walk(f0, np.arange(f0.size)), -1)
    a0, a05 = h0["alpha_med"], h0["hill"]["0.05"]["alpha"]
    check(ad > a0 + 0.5 and 0.8 < a05 < 1.3, "drift thins the down tail: down-trip alpha_med %.2f on an up-drifted walk vs %.2f on the fair one (its top-5 cut %.2f, gambler's ruin); why the control carries the drift" % (ad, a0, a05))
    # 5. swap arithmetic
    t5 = {"swap_mode": 5, "swap_long": -8.6, "swap_short": -1.8, "trade_contract_size": 1.0, "trade_tick_size": 0.1, "trade_tick_value": 0.1, "digits": 1}
    check(abs(swap_cost_pct(t5, "long", 365) - 8.719444) < 1e-5 and abs(swap_cost_pct(t5, "long", 261) - 6.235) < 1e-9,
          "mode 5: -8.6 = 8.72 %% (7/wk) and 6.235 %% (5/wk) a year")
    check(abs(swap_money_per_lot(t5, "long", 365, 4000.0) - 348.78) < 0.01, "mode 5 money: 1 lot of US500 at 4000 pays %.2f USD a year" % swap_money_per_lot(t5, "long", 365, 4000.0))
    t1 = {"swap_mode": 1, "swap_long": -60.0, "swap_short": 19.0, "trade_contract_size": 100.0, "trade_tick_size": 0.01, "trade_tick_value": 1.0, "digits": 2}
    check(abs(swap_cost_pct(t1, "long", 365, 2000.0) - 60 * 365 / (2000 * 100) * 100) < 1e-9 and swap_cost_pct(t1, "short", 365, 2000.0) < 0,
          "mode 1 (gold): -60 points = 60 USD a night per lot, %.2f %% a year at 2000; a positive short swap is income" % swap_cost_pct(t1, "long", 365, 2000.0))
    try:
        swap_cost_pct(dict(t5, swap_mode=2), "long", 365, 1.0)
        check(False, "an unmodelled swap mode must refuse")
    except ValueError:
        check(True, "an unmodelled swap mode refuses (no silent guess)")
    # 6. the loader: traded rows only, mid where the ask traded, spread, holes
    with tempfile.TemporaryDirectory() as td:
        tb = year_start(2015) + np.arange(10) * 3600
        tb[6:] += 6 * 86400
        bid = pd.DataFrame({"time": tb, "open": 10.0, "high": 11.0, "low": 9.0, "close": np.arange(10) + 10.0, "volume": 1.0, "traded": [True] * 9 + [False]})
        ask = bid.copy()
        ask["close"] = ask["close"] + 0.2
        ask = ask.drop(index=3)
        bid.to_parquet(os.path.join(td, "ZZZ_H1.parquet"), index=False)
        ask.to_parquet(os.path.join(td, "ZZZ_ASK_H1.parquet"), index=False)
        b = load_bars("ZZZ", td)
        check(b["time"].size == 9 and abs(b["close"][0] - 10.1) < 1e-12 and b["close"][3] == 13.0 and np.isnan(b["spread"][3])
              and abs(b["spread"][1] - 0.2) < 1e-12 and b["gaps"]["n"] == 1,
              "loader: 9 traded rows, mid 10.1 where the ask traded, bid 13.0 where it did not, spread 0.2, one hole of 6 days")
    # 7. the scoring on a fake world
    def fake(drift, cost, alpha, worst, reach):
        car = {nk: {"long_cost": cost * NIGHTS[nk] / 365, "net_long": drift - cost * NIGHTS[nk] / 365} for nk in NIGHTS}
        return {"span": {"stats": {"drift_pct": drift}, "carry": car, "tail": {"down": {"alpha_med": alpha}}, "worst": {"depth_pct": worst, "anchor": "2020-02-20", "trough": "2020-03-23", "back": "2020-08-18"},
                         "screen": {"ratio": drift / reach, "net": {nk: car[nk]["net_long"] / reach for nk in NIGHTS}}}}
    W = {"US500": fake(10, 8.7, 1.1, 34, 34), "US30": fake(8, 8.7, 1.1, 37, 37), "USTEC": fake(14, 8.7, 1.0, 36, 36), "DE40": fake(5, 7.3, 1.2, 39, 39), "JP225": fake(4, 7.3, 1.0, 33, 33)}
    sc = {p: v for p, v, _ in score(W)}
    check(sc == {"P1": "HIT", "P2": "HIT", "P3": "HIT", "P4": "HIT", "P5": "HIT"}, "scoring: an all-HIT fake world scores five HITs (%s)" % sc)
    W["DE40"] = fake(-1, 7.3, 1.2, 39, 39)
    W["US500"] = fake(10, 8.7, 1.5, 29, 29)
    sc = {p: v for p, v, _ in score(W)}
    check(sc["P1"] == "MISS" and sc["P3"] == "MISS" and sc["P4"] == "MISS", "scoring: a negative DE40, alpha 1.5 and a 29 %% fall turn P1, P3, P4 to MISS (%s)" % sc)
    print("\n[T-637 self-test] %s (%d failures)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 0 if not fails else 1


# ============================================================================== main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--only", default="", help="comma list of markets (mini-run; prints, writes nothing)")
    ap.add_argument("--no-reference", action="store_true", help="skip XAUUSD")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    with io.open(SPEC, encoding="utf-8") as f:
        spec_doc = json.load(f)
    markets = dict(INDICES)
    if not a.no_reference:
        markets.update(REFERENCE)
    if a.only:
        markets = {k: v for k, v in markets.items() if k in a.only.split(",")}
    P = {}
    for sym, rn in markets.items():
        P[sym] = passport(sym, rn, spec_doc, log=lambda s: print(s, flush=True))
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    txt = render(P, fx_reference(), now)
    print(txt)
    if a.write and not a.only:
        out = a.write if os.path.isabs(a.write) else os.path.join(ROOT, a.write)
        io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
        with io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8", newline="\n") as f:
            json.dump({"passports": P, "fx_reference": fx_reference(), "fx_portfolio": FX_REF, "scores": score(P) if all(s in P for s in INDICES) else None,
                       "predictions": PRED, "built": now}, f, indent=1, default=_json_default, ensure_ascii=False)
        print("[T-637] written %s and .json" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
