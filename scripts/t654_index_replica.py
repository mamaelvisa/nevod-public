# -*- coding: utf-8 -*-
"""T-654: THE FAITHFUL TOY ON US500 TICKS - the T-653 tick replica of the engine run on the US500 Dukascopy tape with the 7 live-leg
champion configs transplanted, against the real FX engine documents of the same window. ZERO ENGINE: every number carries DEBT T-645.

THE MACHINE is scripts/t653_toy_fidelity.py IMPORTED, never edited: pair_run (both sides, one tick loop, the stage S5 flags: adaptive
rows, ADX 30/25 kill-switch, M1 vol-candle and spread gates, market-closed windows, op_stop gap ladder), build_rows (the H1 rows),
side_geo / geometry (the step / take tiers and the lot ladder of the card), _m1_range. Its documented FX fidelity: 21 of 21 leg-eras to
the cent (docs/reports/T653_toy_fidelity.txt). This file only builds the INPUTS for an index and the MONEY after the run.

THE RULES (each stated where it is applied; ambiguities chosen and named):
  WINDOW   judged 2015-01-20 .. 2020-07-01 server time (the tape's own time, Dukascopy EET with the EU switch, as the FX tapes); warmup
           of the H1 indicators from 2015-01-20 - 400 x 60 minutes calendar time, as the engine (supervisor_worker, T653 spec).
  TAPE     D:/Nevod_tick_cache_duka_idx/USA500IDXUSD_<month>.parquet, finished months only (a file with its .quality.json beside it,
           every month ending at or before the window end); bid and ask RE-QUANTIZED to the Robo tick 0.1 (round half to even of
           numpy at 1 decimal) before anything else - fills, takes, bars, gates all see the 0.1 tape.
  H1 BARS  built from the re-quantized BID ticks per server hour (open first, high max, low min, close last), traded hours only
           (an hour without a tick has no bar) - the FX documents' rates are bid H1 bars in the same server time.
  SCALE    transplant rule of T-638 (scripts/t638_index_toy.scale_of, mid judged with the early span): k = sd of the day-to-day LOG
           change of the US500 daily mid on the early span (2013-05-01 .. 2014-12-01, UTC H1 bars) x the US500 price at 2015-01-20 /
           the leg's daily vol in pips of ITS early era (2010-05-20 .. 2014-12-01, T632 'dvol'). Both measured BEFORE the judged
           window: no look-ahead. k is index points per FX pip.
  TRANSPLANT  ONE FX pip of the card = k index points, applied by setting the machine's point to k / 10 (the machine's pip is
           10 x point): EVERY price distance of the card and of the engine constants scales by the same k at once - steps, takes,
           tier add-ons and corrections, the gap thresholds (10 pips, the 500-point pull, 4 pips), the vol-candle size (15 pips) and the
           max spread (50 pips); the supervisor ranges (step 5..2000, take 1..5000 pips) stay in card pips. The adaptive rows then
           rescale by the INDEX's own ATR inside the machine (vol_ratio is dimensionless). Takes are rounded to digits 1 (the Robo
           tick 0.1), the M1 range and the spread are counted in machine points (k / 10 index points).
  LOTS     the card's lot ladder is kept in FX lots (the machine compounds and rounds it at 0.01 FX lot exactly as on the leg) and
           one FX lot is M index lots: M = (USD per pip of one FX lot of the leg at its own window start: the T-653 contract C x
           10 x point) / (USD per index point per lot (1.0, contract 1) x k). So one lot-step (0.01 FX lot) moves the same money per
           transplanted pip on US500 as the leg's first knee per pip on the leg. Index lots = FX lots x M are NOT re-rounded to the
           Robo volume step 0.01 (the shape stays the leg's; the error is under 0.005 / (0.01 x M) of a knee). Income, floor and
           margin are linear in M, so yearly income / floor does not depend on M beyond the cents rounding of costs.
  SWAP     mode 5 (Robo US500 long -8.6 / short -1.8 percent a year of the current price, 360-day year, T578): every 00:00 server
           rollover R from Monday to Friday each open lot pays rate / 100 / 360 x price(R) x contract; price(R) = the last bid
           (long) / ask (short) before R. The triple day is unknown: two bounds - 5/wk (Mon-Fri x1) and 7/wk (the Thursday 00:00
           rollover x3, the engine's hardcoded day). The machine runs with swap 0; the swap is added after the run from the lots
           open at each R (reconstructed exactly from the machine's hourly floating and margin), per basket at its close and accrued
           into the hourly floating (MT5 equity carries the accrued swap; the FX documents' floating does not, their swap is cents).
           Verified against the machine's own swap (a second run with swap on) in the mini-run.
  COMMISSION  the FX default of the engine (0.001 percent of lot x contract x price per deal, rounded to cents) - what the engine
           would charge an index today (T-645, unknown at Robo).
  MARGIN   unknown (calc mode 2): lots x contract x price(open) / leverage at 1:10, 1:20, 1:50 (main 1:20); two-sided: the larger
           side (margin_hedged 0.5 read as T-638 did). Stop-out 50 percent (the lab default of the piggy machine = Robo).
  CLOSED   the tape's own closed periods (no tick = no action; counted: gaps over 30 minutes inside a week) plus the engine's
           23:55-00:05 server window (opens, adds and takes refused) - the Dukascopy US500 tape stops near 23:00 server.
  SIDES    the per-side walk of the history eras (shared=False, fallback=False, as t653 runs the T-629 documents): the two sides
           are independent, so ONE pair run gives buy-only (its long side), sell-only (short) and two-sided (both on one account).
  MONEY    the piggy rule: t629_side_burden.row = t508_floor_levers._row_of (liquidation income, the piggy floor of
           t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp, closed cycles = trades). The floor date =
           the hour the same machine dies at capital = floor - 0.01 percent (dead_at).
  COMPARATOR  the real FX engine documents logs/t614_farm_pool/t629/<SYM>_noop_2015-01-20_2022-05-01.farm.json.gz (the T-629 mid
           controls, both sides as they run) cut to 2015-01-20 .. 2020-07-01 by t629_side_burden.window_leg, the same row(): per leg,
           the median single leg and the 7-leg portfolio (t508._joint_leg).

    python -X utf8 scripts/t654_index_replica.py --self-test
    python -X utf8 scripts/t654_index_replica.py --mini                 # judged mini-run: EURUSD config, 2015-01-20..2016-01-20
    python -X utf8 scripts/t654_index_replica.py --run                  # the 7 configs on the full window -> logs/t654/*.json
    python -X utf8 scripts/t654_index_replica.py --report --write docs/reports/T654_index_replica.txt

table:ok - the run-result tables go through scripts/verdict_table.py (per config, control = its own FX leg); the compact summary rows
  carry yearly, both halves (income, floor) and trades, stated as a summary of those tables.
rank:ok - nothing is selected: all 7 transplanted configs are reported with their median; the floor date is a fact of one run.
leg:ok - the unit is the config paired with its own FX leg; the cross-config words come from leg_or_law.judge.
money:ok - every floor is t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine (mode tp) via t508._row_of; the swap
  accrual adds a cost to the floating before the machine sees it, it is not a second money rule.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import math
import os
import re
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t653_toy_fidelity as T          # noqa: E402  the machine, imported (never edited here)

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
TICKS = "D:/Nevod_tick_cache_duka_idx"
FEED = "USA500IDXUSD"
A_DAY, B_DAY = "2015-01-20", "2020-07-01"
MINI = ("EURUSD", "2015-01-20", "2016-01-20")
WARM_S = 400 * 60 * 60                   # 400 x 60 minutes of calendar time before date_from (the engine's warmup)
TICK = 0.1                               # Robo .US500Cash trade_tick_size; digits 1
DIGITS = 1
CONTRACT = 1.0                           # trade_contract_size; USD per index point per lot = 1.0 (T578)
SWAP_PCT = {"long": -8.6, "short": -1.8}  # swap mode 5, percent a year of the price, 360-day year (T578, read 2026-10-09)
BOUNDS = ("7/wk", "5/wk")
MAIN_BOUND = "7/wk"
LEVS = (10, 20, 50)
MAIN_LEV = 20
STOP_OUT = 50.0
GAP_CLOSED_S = 30 * 60
YEAR = 365.25 * 86400.0
TIE = 0.02                               # the t508 / t638 tie band on yearly (2 percent of |FX yearly|)
MATERIAL = 0.10                          # leg_or_law 'material' effect, the T-638 threshold (yearly income / floor)
CRASH = ("2020-02-20", "2020-04-01")
CACHE = os.path.join(ROOT, "logs", "t654")
SENS_LONG = (-6.0, -4.3, 0.0)            # the historical long-swap sensitivity of the window option (reader of T-654, correction 2)
MID = ("2015-01-20", "2022-05-01")       # the whole mid era (T-654 extension, predict_mid_1103)
PRED_MID = [("W1", 0.50, "the US500 buy-only replica median over the 7 configs beats the FX 7-leg portfolio 0.050 at 1:20, swap 7/wk"),
            ("W2", 0.60, "it stays below the median single FX leg 0.087"),
            ("W3", 0.65, "the 2020-07..2022-04 rally adds more than 0.02 to the US500 median yearly compared with the 2015-01..2020-07 "
                         "window (0.043)"),
            ("W4", 0.70, "own-leg pairing stays at most 4 wins of 7")]
ARMS = ("buy", "two", "sell")
ARM_NAME = {"buy": "buy-only", "two": "two-sided", "sell": "sell-only"}
PRED = [("U1", 0.50, "buy-only US500 on the replica, median over the 7 transplanted live-leg configs, beats the MEDIAN SINGLE real FX leg "
                     "(engine documents cut to the same window) on yearly income / piggy floor on 2015-01-20..2020-07-01 at 1:20"),
        ("U2", 0.60, "the ADX kill-switch blocks more than 30 percent of the hours a flat US500 side could open a basket (indices trend "
                     "more than FX)"),
        ("U3", 0.70, "the buy-only floor is set inside 2020-02-20..2020-04-01 on at least 5 of 7 configs"),
        ("U4", 0.70, "the two-sided replica earns less than buy-only on the median config"),
        ("U5", 0.55, "the replica on US500 differs from the T-638 H1 toy by more than 25 percent in yearly ratio on the median config "
                     "(the gates matter more than the path)")]
DEBT = ("DEBT T-645: zero-engine replica of the engine on an index CFD the engine cannot run; unknown and assumed here: the margin of "
        "calc mode 2 (swept 1:10 / 1:20 / 1:50, two-sided = the larger side), the triple-swap weekday (bounded 5/wk vs 7/wk), the "
        "commission (the engine's FX default), the sessions (Dukascopy's tape: 15-17 traded hours a day 2015-2017, 20-23 from 2018; not "
        "Robo's), the EA's pip on a "
        "digits-1 symbol (the transplant sets it to k index points)")


def _ns(day: str) -> int:
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()) * 10 ** 9


def _day(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d")


def _f(x, nd=3):
    return "-" if x is None or (isinstance(x, float) and x != x) else "%.*f" % (nd, x)


def _med(v):
    v = [x for x in v if x is not None and x == x]
    return float(np.median(v)) if v else None


# ----------------------------------------------------------------------------- the tape
def tick_files(a_ns: int, b_ns: int, d: str = TICKS) -> list:
    """Finished monthly files covering [a, b): a .quality.json beside the parquet, the month ending at or before b's month end."""
    out = []
    for p in sorted(glob.glob(os.path.join(d, "%s_*.parquet" % FEED))):
        m = re.search(r"_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", os.path.basename(p))
        if not m:
            continue
        s, e = _ns(m.group(1)), _ns(m.group(2))
        if e <= a_ns or s >= b_ns:
            continue
        if not os.path.exists(p + ".quality.json"):
            raise SystemExit("[t654] %s has no .quality.json - an unfinished month, refused" % p)
        out.append(p)
    return out


def requant(x: np.ndarray, tick: float = TICK) -> np.ndarray:
    """Re-quantize a 0.001 tape to the Robo tick (0.1): nearest multiple, numpy rounding."""
    return np.round(np.asarray(x, dtype=np.float64), int(round(-math.log10(tick))))


def read_tape(a_ns: int, b_ns: int, log=print) -> dict:
    files = tick_files(a_ns, b_ns)
    parts = [T.read_ticks(p, a_ns, b_ns) for p in files]
    tn = np.concatenate([p[0] for p in parts])
    bid = np.concatenate([p[1] for p in parts])
    ask = np.concatenate([p[2] for p in parts])
    if tn.size and np.any(np.diff(tn) < 0):
        o = np.argsort(tn, kind="stable")
        tn, bid, ask = tn[o], bid[o], ask[o]
    raw_spread = float(np.median(ask - bid)) if tn.size else None
    bid, ask = requant(bid), requant(ask)
    log("[t654] tape %s..%s: %d files, %d ticks, median raw spread %.3f, re-quantized to %.1f" % (
        _day(a_ns // 10 ** 9), _day(b_ns // 10 ** 9), len(files), tn.size, raw_spread or 0.0, TICK))
    return {"tn": tn, "bid": bid, "ask": ask, "files": [os.path.basename(p) for p in files], "raw_spread": raw_spread}


def h1_bars(tn: np.ndarray, bid: np.ndarray):
    """BID H1 bars per server hour (traded hours only), the frame t653.build_rows / indicators read."""
    import pandas as pd
    h = tn // (3600 * 10 ** 9)
    st = np.flatnonzero(np.r_[True, h[1:] != h[:-1]])
    en = np.r_[st[1:], h.size]
    return pd.DataFrame({"time": (h[st] * 3600).astype(np.int64), "open": bid[st], "high": np.maximum.reduceat(bid, st),
                         "low": np.minimum.reduceat(bid, st), "close": bid[en - 1]})


def closed_periods(tn: np.ndarray) -> dict:
    """Gaps over 30 minutes: inside a week (both ends Mon-Fri of one week, the gap under 2 days) and weekend ones."""
    s = tn // 10 ** 9
    g = np.diff(s)
    idx = np.flatnonzero(g > GAP_CLOSED_S)
    wd0 = ((s[idx] // 86400) + 3) % 7
    wd1 = ((s[idx + 1] // 86400) + 3) % 7
    inside = (g[idx] < 2 * 86400) & (wd0 <= 4) & (wd1 <= 4) & (wd1 >= wd0)
    gi = g[idx][inside]
    return {"inside": int(inside.sum()), "weekend": int((~inside).sum()), "inside_med_h": float(np.median(gi) / 3600.0) if gi.size else None,
            "inside_hours": float(gi.sum() / 3600.0)}


def session_profile(a_ns: int, b_ns: int) -> dict:
    """Per calendar year of the window: traded server hours per traded day, the usual first and last traded hour, and the ticks inside
    the engine's 23:55-00:05 market-closed window (read from the tape's time column only)."""
    import pyarrow.parquet as pq
    out = {}
    for p in tick_files(a_ns, b_ns):
        t = pq.read_table(p, columns=["time"]).column("time").cast("int64").to_numpy()
        t = t[(t >= a_ns) & (t < b_ns)]
        if not t.size:
            continue
        y = _day(t[0] // 10 ** 9)[:4]
        o = out.setdefault(y, {"hours": set(), "days": set(), "first": [], "last": [], "closed_ticks": 0})
        h = np.unique(t // (3600 * 10 ** 9))
        d = np.unique(t // (86400 * 10 ** 9))
        o["hours"].update(h.tolist())
        o["days"].update(d.tolist())
        hd = h // 24
        for dd in d:
            hh = h[hd == dd] % 24
            o["first"].append(int(hh.min()))
            o["last"].append(int(hh.max()))
        mod = (t // 60000000000) % 1440
        o["closed_ticks"] += int(((mod < 5) | (mod >= 1435)).sum())
    res = {}
    for y, o in sorted(out.items()):
        res[y] = {"hours_per_day": len(o["hours"]) / max(1, len(o["days"])), "first_hour": int(np.median(o["first"])),
                  "last_hour": int(np.median(o["last"])), "days": len(o["days"]), "closed_ticks": o["closed_ticks"]}
    return res


def nights(a_ns: int, b_ns: int) -> tuple:
    """00:00 server rollovers Mon..Fri inside [a, b) and their weights for the two bounds (5/wk x1; 7/wk the Thursday 00:00 x3)."""
    days = np.arange(a_ns // (86400 * 10 ** 9), b_ns // (86400 * 10 ** 9) + 1)
    wd = (days + 3) % 7
    R = days[wd <= 4] * 86400 * 10 ** 9
    wdr = wd[wd <= 4]
    keep = (R > a_ns) & (R < b_ns)
    R, wdr = R[keep], wdr[keep]
    return R.astype(np.int64), {"5/wk": np.ones(R.size), "7/wk": np.where(wdr == 3, 3.0, 1.0)}


def machine_tape(tape: dict, a_ns: int, b_ns: int, k: float, M: float, swap_bound: str | None = None) -> dict:
    """The t653 tape dict for the index at scale k: machine point = k / 10 (one card pip = k index points), digits 1, swap mode 5
    expressed in the machine's terms (swpts x point x rate = percent / 100 / 360 x price x M per FX lot) - 0 unless a bound is asked."""
    tn, bid, ask = tape["tn"], tape["bid"], tape["ask"]
    i0, i1 = np.searchsorted(tn, a_ns), np.searchsorted(tn, b_ns)
    tn, bid, ask = tn[i0:i1], bid[i0:i1], ask[i0:i1]
    point = k / 10.0
    hours = tn // (3600 * 10 ** 9)
    uh, hid = np.unique(hours, return_inverse=True)
    R, W = nights(a_ns, b_ns)
    j = np.searchsorted(tn, R, side="left") - 1
    jj = np.clip(j, 0, tn.size - 1)
    conv = {"long": {"C": M * CONTRACT, "rate": bid[jj] * M * CONTRACT}, "short": {"C": M * CONTRACT, "rate": ask[jj] * M * CONTRACT}}
    on = swap_bound is not None
    sp = {"point": point, "digits": DIGITS, "profit": "USD", "src": "T578 .US500Cash (contract 1, tick 0.1, swap mode 5)",
          "swap_long": (SWAP_PCT["long"] / 100.0 / 360.0 / point) if on else 0.0,
          "swap_short": (SWAP_PCT["short"] / 100.0 / 360.0 / point) if on else 0.0, "C_static": M * CONTRACT}
    return {"tn": tn, "bid": bid, "ask": ask, "rng": T._m1_range(tn, bid, point), "spr": np.rint((ask - bid) / point).astype(np.int64),
            "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid.astype(np.int64), "H": int(uh.size),
            "hour_s": (uh * 3600).astype(np.int64), "N": int(tn.size), "point": point, "digits": DIGITS, "t_end": b_ns,
            "spec": sp, "R": R, "w": W[swap_bound] if on else W["7/wk"], "W": W, "conv": conv, "j_R": j, "k": k, "M": M}


# ----------------------------------------------------------------------------- the transplant
def scales(log=print) -> dict:
    """k per leg by the T-638 mid rule (early span vol of US500 x the price at 2015-01-20 / the leg's early-era daily vol in pips)."""
    import t638_index_toy as I
    bars = I.load_bars("US500")
    cov = I.coverage(bars)
    geos = I.geometries(LEGS)
    sc = I.scale_of(bars, cov, {l: geos[l] for l in LEGS}, "mid")
    log("[t654] scale: US500 early span sd_log %.5f, price at the judged start %.1f; k %s" % (
        sc["sd_log"], sc["p0"], " ".join("%s %.3f" % (l, sc["k"][l]) for l in LEGS)))
    return {"k": sc["k"], "sd_log": sc["sd_log"], "p0": sc["p0"], "dvol_early": {l: float(geos[l]["dvol"]["early"]) for l in LEGS},
            "t638_card": {l: geos[l]["card"] for l in LEGS}, "_bars": bars, "_cov": cov, "_geos": geos}


def fx_usd_per_pip(sym: str, cfg: dict) -> tuple:
    """USD per pip of ONE FX lot of the leg at its window start: the t653 static contract C (buy side) x 10 x point."""
    sp = T.spec_of(sym)
    C = None
    p = os.path.join(T.CACHE, "cell_%s_mid.json" % sym)
    if os.path.exists(p):
        with io.open(p, encoding="utf-8") as f:
            ci = json.load(f).get("cinfo") or ""
        m = re.search(r"C buy ([0-9.]+)", ci)
        if m:
            C = float(m.group(1))
        elif "USD-quoted" in ci:
            C = 100000.0
    src = "logs/t653/cell_%s_mid.json cinfo" % sym
    if C is None:
        C, src = 100000.0, "fallback 100000 (no t653 cell cache)"
    return C * 10.0 * sp["point"], src


def lot_scale(usd_pip_lot: float, k: float) -> float:
    """M index lots per FX lot: the same money per transplanted pip (k index points x 1 USD per point per index lot)."""
    return usd_pip_lot / (CONTRACT * 1.0 * k)


# ----------------------------------------------------------------------------- one run
def flags_final() -> dict:
    return dict(T.STAGES[-1][2], shared=False, fallback=False)


def run_config(tp: dict, bars, cfg: dict, sides=("long", "short")) -> tuple:
    rowsd, geod = {}, {}
    for s in sides:
        rowsd[s] = T.build_rows(bars, tp["tn"], cfg, s, True, True)
        geod[s] = T.side_geo(tp, cfg, s, rowsd[s])
    runs = T.pair_run(tp, geod, rowsd, flags_final())
    return runs, rowsd


def _hour_last(tp: dict) -> np.ndarray:
    hid = tp["hid"]
    return np.r_[np.flatnonzero(np.diff(hid)), hid.size - 1].astype(np.int64)


def swap_post(tp: dict, run: dict, side: str, bound: str, pct: float | None = None) -> dict:
    """The mode-5 swap of one side added after the run. Lots open at each rollover R = L at the hour's last tick before R,
    reconstructed from the machine's floating (C (b L - W) for a buy, C (W - a L) for a sell) and margin (C W / LEVERAGE): exact when
    that tick carried no add (fl is taken before the tick's action, mg after). Returns the per-basket swap of the closed baskets,
    the terminal basket's swap to the end and the accrued swap per hour of the open basket."""
    tn = tp["tn"]
    C = tp["conv"][side]["C"]
    e = _hour_last(tp)
    fl, mg = run["fl"], run["mg"]
    Wh = mg * T.LEVERAGE / C
    px = tp["bid"][e] if side == "long" else tp["ask"][e]
    L = np.where(mg > 0, ((fl / C + Wh) / px) if side == "long" else ((Wh - fl / C) / px), 0.0)
    R, j = tp["R"], tp["j_R"]
    w = tp["W"][bound]
    ok = j >= 0
    hR = np.where(ok, tp["hid"][np.clip(j, 0, tn.size - 1)], 0)
    LR = np.where(ok, L[hR], 0.0)
    rate = tp["conv"][side]["rate"]
    p_ = SWAP_PCT[side] if pct is None else pct                          # pct: the historical-rate sensitivity (T-654 mid), default today's
    charge = p_ / 100.0 / 360.0 * w * LR * rate                          # rate = price(R) x M x contract
    O = run["open"].astype(np.int64)
    Cc = run["close"].astype(np.int64)
    last_c = int(Cc[-1]) if Cc.size else 0
    O2 = np.r_[O, last_c]
    C2 = np.r_[Cc, tn.size + 1]
    mR = np.searchsorted(O2, np.where(ok, j, -1), side="right") - 1
    inb = ok & (mR >= 0) & (np.where(mR >= 0, C2[np.clip(mR, 0, None)], 0) > j) & (LR > 0)
    S = np.bincount(mR[inb], weights=charge[inb], minlength=O2.size)
    cum = np.r_[0.0, np.cumsum(np.where(inb, charge, 0.0))]
    kh = np.searchsorted(R, tn[e], side="right")
    mh = np.searchsorted(O2, e, side="right") - 1
    valid = (mh >= 0) & (mg > 0) & (C2[np.clip(mh, 0, None)] > e)
    ko = np.searchsorted(R, tn[O2[np.clip(mh, 0, None)]], side="right")
    acc = np.where(valid, cum[kh] - cum[ko], 0.0)
    return {"basket": np.round(S[:-1], 2), "terminal": float(S[-1]), "accrued": acc, "total": float(charge[inb].sum()),
            "lots_at_R": LR, "lots_end": float(L[-1]) if L.size else 0.0}


def side_series(tp: dict, run: dict, side: str, bound: str, pct: float | None = None) -> dict:
    sw = swap_post(tp, run, side, bound, pct=pct)
    ce = tp["tn"][run["close"]] // 10 ** 9
    prof = run["profit"] + sw["basket"]
    mg = run["mg"]
    flat = np.flatnonzero(mg <= 0)
    open_end = bool(mg.size) and mg[-1] > 0
    since = int(tp["hour_s"][flat[-1] + 1]) if (open_end and flat.size) else (int(tp["hour_s"][0]) if open_end else None)
    return {"fl": run["fl"] + sw["accrued"], "fl_noswap": run["fl"], "mg": run["mg"], "cycles": [(int(x - x % 3600), float(p)) for x, p in zip(ce, prof)],
            "price": float(run["profit"].sum()), "swap_closed": float(sw["basket"].sum()), "swap_terminal": float(sw["terminal"]),
            "swap_total": sw["total"], "baskets": int(run["close"].size), "orders": int(run["levels"].sum()),
            "deep": int((run["levels"] >= 10).sum()), "kmax": int(run["levels"].max()) if run["levels"].size else 0,
            "end": {"open": bool(open_end), "lots_fx": sw["lots_end"] if open_end else 0.0, "since": _day(since) if since else None,
                    "fl_price": float(run["fl"][-1]) if mg.size else 0.0, "swap_accrued": float(sw["accrued"][-1]) if mg.size else 0.0}}


def arm_leg(tp: dict, ser: dict, arm: str, lev: float, accrue: bool = True) -> dict:
    sides = {"buy": ("long",), "sell": ("short",), "two": ("long", "short")}[arm]
    key = "fl" if accrue else "fl_noswap"
    fl = sum(np.round(ser[s][key], 2) for s in sides)
    mgs = [ser[s]["mg"] * T.LEVERAGE / lev for s in sides]
    mg = mgs[0] if len(mgs) == 1 else np.maximum(mgs[0], mgs[1])
    hours = [(int(h), float(f), float(m)) for h, f, m in zip(tp["hour_s"], fl, mg)]
    cyc = sorted(c for s in sides for c in ser[s]["cycles"])
    return {"hours": hours, "cycles": cyc, "fl0": 0.0, "carried": False}


def floor_date(leg: dict, floor: float):
    import t268_mutual_aid as M
    if not floor or floor == float("inf"):
        return None
    # piggy_capital stops its bisection at max(0.5, 1e-5 x capital): just below that band the machine is dead
    r = M.withdrawal_machine({"X": leg}, capital=max(0.0, floor - max(0.6, 2.1e-5 * floor)), mode="tp", stop_out_pct=STOP_OUT)
    return _day(r["dead_at"]) if r.get("dead_at") is not None else None


def money_row(leg: dict, years: float) -> dict:
    import t629_side_burden as B
    r = B.row(leg, years)
    closed = sum(p for _t, p in leg["cycles"])
    term = leg["hours"][-1][1] if leg["hours"] else 0.0
    return {"income": r["income"], "floor": r["floor"], "yearly": r["yearly"], "trades": r["trades"], "closed": closed, "terminal": term,
            "floor_at": floor_date(leg, r["floor"])}


def adx_stats(tp: dict, rows: dict, run: dict) -> dict:
    """ADX state per hour (the row in effect at the hour's last tick) against the side being flat at that hour's end."""
    e = _hour_last(tp)
    at, ofo = rows["at"], rows["ofo"]
    idx = np.searchsorted(at, e, side="right") - 1
    trend = np.where(idx >= 0, ofo[np.clip(idx, 0, None)] == 0, False)
    flat = run["mg"] <= 0
    return {"hours": int(e.size), "trend_hours": int(trend.sum()), "flat_hours": int(flat.sum()), "flat_trend_hours": int((flat & trend).sum()),
            "trend_share_hours": float(trend.mean()) if e.size else None,
            "trend_share_rows": (rows["trend_rows"] / rows["n_rows"]) if rows["n_rows"] else None,
            "flat_blocked_share": float((flat & trend).sum() / flat.sum()) if flat.sum() else None,
            "steps_distinct": int(np.unique(rows["step"][rows["ofo"] == 1]).size), "vr_med": rows["vr_med"]}


def config_cell(sym: str, tape: dict, bars, sc: dict, a_ns: int, b_ns: int, log=print, swap_check: bool = False, sens: bool = False) -> dict:
    t0 = time.time()
    src = T.sources(sym, "mid")
    cfg = src["cfg"]
    k = float(sc["k"][sym])
    upl, upl_src = fx_usd_per_pip(sym, cfg)
    M = lot_scale(upl, k)
    tp = machine_tape(tape, a_ns, b_ns, k, M)
    years = (b_ns - a_ns) / 1e9 / YEAR
    runs, rowsd = run_config(tp, bars, cfg)
    t_run = time.time() - t0
    out = {"sym": sym, "k": k, "point": tp["point"], "M": M, "usd_pip_lot": upl, "usd_pip_src": upl_src, "cfg_src": src["cfg_src"],
           "ticks": tp["N"], "hours": tp["H"], "years": years, "run_s": t_run,
           "base": {sd: {"step": cfg["grid_step_base_pips_" + sd], "take": cfg["take_proffit_base_pips_" + sd],
                         "step_pts": cfg["grid_step_base_pips_" + sd] * k, "take_pts": cfg["take_proffit_base_pips_" + sd] * k,
                         "lot0_idx": cfg["lots_base_" + sd] * M} for sd in ("buy", "sell")},
           "ctr": {s: runs[s]["ctr"] for s in runs}, "adx": {s: adx_stats(tp, rowsd[s], runs[s]) for s in runs},
           "rows": {s: {"n": rowsd[s]["n_rows"], "trend": rowsd[s]["trend_rows"]} for s in rowsd}, "arms": {}}
    for bound in BOUNDS:
        ser = {s: side_series(tp, runs[s], s, bound) for s in runs}
        out.setdefault("swap", {})[bound] = {s: {"closed": ser[s]["swap_closed"], "terminal": ser[s]["swap_terminal"], "total": ser[s]["swap_total"]}
                                             for s in ser}
        for arm in ARMS:
            sides = {"buy": ("long",), "sell": ("short",), "two": ("long", "short")}[arm]
            A = out["arms"].setdefault(arm, {"trades": sum(ser[s]["baskets"] for s in sides), "orders": sum(ser[s]["orders"] for s in sides),
                                             "deep": sum(ser[s]["deep"] for s in sides), "kmax": max(ser[s]["kmax"] for s in sides),
                                             "price_closed": sum(ser[s]["price"] for s in sides)})
            A[bound] = {"swap": sum(ser[s]["swap_closed"] + ser[s]["swap_terminal"] for s in sides), "lev": {}}
            for lev in LEVS:
                A[bound]["lev"][str(lev)] = money_row(arm_leg(tp, ser, arm, lev), years)
            if bound == MAIN_BOUND or sens:
                A[bound]["noaccrual_%d" % MAIN_LEV] = money_row(arm_leg(tp, ser, arm, MAIN_LEV, accrue=False), years)
        if bound == MAIN_BOUND:
            out["end"] = {s: ser[s]["end"] for s in ser}
    if sens:
        # the historical-swap sensitivity (reader of T-654, correction 2): the LONG rate replaced, the short kept at -1.8; 1:20, 7/wk,
        # with the swap accrued in the floating and in the FX documents' convention (swap booked at the close only)
        for pct in SENS_LONG:
            ser = {s: side_series(tp, runs[s], s, MAIN_BOUND, pct=(pct if s == "long" else None)) for s in runs}
            for arm in ("buy", "two"):
                out.setdefault("sens", {}).setdefault("%.1f" % pct, {})[arm] = {
                    "acc": money_row(arm_leg(tp, ser, arm, MAIN_LEV), years),
                    "noacc": money_row(arm_leg(tp, ser, arm, MAIN_LEV, accrue=False), years),
                    "swap": sum(ser[s]["swap_closed"] + ser[s]["swap_terminal"] for s in ({"buy": ("long",), "two": ("long", "short")}[arm]))}
    if swap_check:
        out["swap_check"] = check_swap(tp, bars, cfg, runs)
    log("[t654] %s: k %.3f point %.4f M %.2f, %d ticks, run %.0f s, buy yearly %s (1:20 7/wk) floor at %s, two %s, total %.0f s" % (
        sym, k, tp["point"], M, tp["N"], t_run, _f(out["arms"]["buy"][MAIN_BOUND]["lev"]["20"]["yearly"]),
        out["arms"]["buy"][MAIN_BOUND]["lev"]["20"]["floor_at"], _f(out["arms"]["two"][MAIN_BOUND]["lev"]["20"]["yearly"]), time.time() - t0))
    return out


def check_swap(tp0: dict, bars, cfg: dict, runs0: dict) -> dict:
    """The post-hoc swap against the machine's own swap: the same run with swap mode 5 on (7/wk), basket by basket."""
    tp1 = dict(tp0)
    tp1["spec"] = dict(tp0["spec"], swap_long=SWAP_PCT["long"] / 100.0 / 360.0 / tp0["point"], swap_short=SWAP_PCT["short"] / 100.0 / 360.0 / tp0["point"])
    tp1["w"] = tp0["W"]["7/wk"]
    runs1, _ = run_config(tp1, bars, cfg)
    out = {}
    for s in runs0:
        r0, r1 = runs0[s], runs1[s]
        same = (np.array_equal(r0["open"], r1["open"]) and np.array_equal(r0["close"], r1["close"]) and np.array_equal(r0["levels"], r1["levels"]))
        sw = swap_post(tp0, r0, s, "7/wk")
        d = (r1["profit"] - r0["profit"]) - sw["basket"] if same else None
        tol = 0.005 * r0["levels"] + 0.011
        out[s] = {"same_path": bool(same), "baskets": int(r0["close"].size), "machine_swap": float((r1["profit"] - r0["profit"]).sum()) if same else None,
                  "post_swap": float(sw["basket"].sum()), "max_abs_diff": float(np.abs(d).max()) if same and d.size else None,
                  "within_rounding": int((np.abs(d) <= tol).sum()) if same else None}
    return out


# ----------------------------------------------------------------------------- the FX comparator
def fx_rows(a_day: str, b_day: str, log=print) -> dict:
    import t629_side_burden as B
    import t508_floor_levers as F
    years = (_ns(b_day) - _ns(a_day)) / 1e9 / YEAR
    legs, out = {}, {}
    for sym in LEGS:
        d = T.real_doc(sym, "mid", None)
        d["window"] = [a_day, b_day]
        leg = B.window_leg(d)
        r = money_row(leg, years)
        a, b = B._ep(a_day), B._ep(b_day)
        orders = 0
        open_end = []
        for c in d.get("cycles_raw") or []:
            if c.get("closed") and c.get("close_time") and a <= B._ep(c["close_time"]) < b:
                orders += int(c.get("levels") or 0)
            if c.get("open_time") and B._ep(c["open_time"]) < b and not (c.get("closed") and c.get("close_time") and B._ep(c["close_time"]) < b):
                open_end.append({"side": "buy" if c.get("direction") == 1 else "sell", "levels": int(c.get("levels") or 0),
                                 "since": str(c["open_time"])[:10], "profit": float(c.get("profit") or 0.0)})
        r.update({"orders": orders, "open_end": open_end, "carried": leg.get("carried"), "doc": "logs/t614_farm_pool/t629/%s_noop_2015-01-20_2022-05-01.farm.json.gz" % sym})
        out[sym] = r
        legs[sym] = leg
        log("[t654] FX %s %s..%s: income %.0f floor %.0f yearly %s trades %d floor at %s" % (
            sym, a_day, b_day, r["income"], r["floor"], _f(r["yearly"]), r["trades"], r["floor_at"]))
    j = F._joint_leg([legs[s] for s in LEGS])
    out["_portfolio"] = money_row(j, years)
    out["_portfolio"]["orders"] = sum(out[s]["orders"] for s in LEGS)
    return out


# ----------------------------------------------------------------------------- the T-638 H1 toy on the same window (U5)
def h1_toy(sc: dict, a_day: str, b_day: str, log=print) -> dict:
    import t638_index_toy as I
    terms = I.spec_terms("US500")
    a, b = I._ep(a_day), I._ep(b_day)
    cell = I.run_cell(sc["_bars"], a, b, sc["_geos"], {l: sc["k"][l] for l in LEGS}, terms, orders=("natural",))
    out = {}
    for l in LEGS:
        c = cell["natural"][l]
        out[l] = {arm: {"yearly": c[arm][MAIN_BOUND]["yearly"][MAIN_LEV], "income": c[arm][MAIN_BOUND]["income"],
                        "floor": c[arm][MAIN_BOUND]["floor"][MAIN_LEV], "floor_at": c[arm][MAIN_BOUND]["floor_at"][MAIN_LEV],
                        "trades": c[arm]["trades"]} for arm in ("buy", "two")}
    log("[t654] T-638 H1 toy %s..%s buy yearly 1:20 7/wk: %s" % (a_day, b_day, " ".join("%s %s" % (l, _f(out[l]["buy"]["yearly"])) for l in LEGS)))
    return out


def h1_path_study(log=print) -> dict:
    """The SAME replica machine on an H1 path of the same US500 bars (t653.bar_tape: 4 pseudo ticks per bar, ask = bid + the hour's mean
    tick spread) - separates the path (ticks vs H1) from the mechanics (replica vs the T-638 toy) for U5's reason."""
    a_ns, b_ns = _ns(A_DAY), _ns(B_DAY)
    sc = scales(log=log)
    tape = read_tape(a_ns - WARM_S * 10 ** 9, b_ns, log=log)
    bars = h1_bars(tape["tn"], tape["bid"])
    years = (b_ns - a_ns) / 1e9 / YEAR
    out = {}
    for sym in LEGS:
        cfg = T.sources(sym, "mid")["cfg"]
        k = float(sc["k"][sym])
        upl, _src = fx_usd_per_pip(sym, cfg)
        M = lot_scale(upl, k)
        tp = machine_tape(tape, a_ns, b_ns, k, M)
        tp["bars"] = bars
        tb = T.bar_tape(tp, a_ns, b_ns)
        del tp
        tph = machine_tape({"tn": tb["tn"], "bid": tb["bid"], "ask": tb["ask"]}, a_ns, b_ns, k, M)
        runs, _rows = run_config(tph, bars, cfg)
        ser = {s: side_series(tph, runs[s], s, MAIN_BOUND) for s in runs}
        out[sym] = {}
        for arm in ("buy", "two"):
            m = money_row(arm_leg(tph, ser, arm, MAIN_LEV), years)
            sides = ("long",) if arm == "buy" else ("long", "short")
            m["trades_n"] = sum(ser[s]["baskets"] for s in sides)
            out[sym][arm] = m
        log("[t654] H1 path %s: buy yearly %s floor at %s, two %s (%d pseudo ticks)" % (
            sym, _f(out[sym]["buy"]["yearly"]), out[sym]["buy"]["floor_at"], _f(out[sym]["two"]["yearly"]), tph["N"]))
    return out


# ----------------------------------------------------------------------------- mini-run
def mini(log=print, sym: str = MINI[0], a_day: str = MINI[1], b_day: str = MINI[2], cache: str = CACHE, sens: bool = False) -> dict:
    a_ns, b_ns = _ns(a_day), _ns(b_day)
    t0 = time.time()
    sc = scales(log=log)
    tape = read_tape(a_ns - WARM_S * 10 ** 9, b_ns, log=log)
    bars = h1_bars(tape["tn"], tape["bid"])
    i0 = int(np.searchsorted(tape["tn"], a_ns))
    cp = closed_periods(tape["tn"][i0:])
    log("[t654] mini: %d H1 bars from %s (warmup %d h before %s), closed periods inside a week %d (median %.1f h), weekend %d" % (
        len(bars), _day(bars["time"].iloc[0]), int((a_ns // 10 ** 9 - bars["time"].iloc[0]) // 3600), a_day, cp["inside"], cp["inside_med_h"] or 0, cp["weekend"]))
    c = config_cell(sym, tape, bars, sc, a_ns, b_ns, log=log, swap_check=True, sens=sens)
    c["mini_window"] = [sym, a_day, b_day]
    c["closed_periods"] = cp
    c["bars"] = len(bars)
    c["wall_s"] = time.time() - t0
    c["ticks_per_s"] = c["ticks"] / max(c["run_s"], 1e-9)
    os.makedirs(cache, exist_ok=True)
    with io.open(os.path.join(cache, "mini.json"), "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1, default=str)
    log(render_mini(c))
    return c


def render_mini(c: dict) -> str:
    mw = c.get("mini_window") or MINI
    L = ["MINI-RUN: %s config on US500 %s..%s (one config, one year), the S5 machine" % (mw[0], mw[1], mw[2])]
    L.append("  scale k %.3f index points per card pip (machine point %.4f), M %.2f index lots per FX lot (first knee %.3f index lots), "
             "%d ticks, %d hours, %d H1 bars, machine run %.0f s" % (c["k"], c["point"], c["M"], c["base"]["buy"]["lot0_idx"], c["ticks"],
                                                                     c["hours"], c["bars"], c["run_s"]))
    L.append("  base buy step %d pips = %.2f index points, take %d pips = %.2f points; sell step %d = %.2f, take %d = %.2f" % (
        c["base"]["buy"]["step"], c["base"]["buy"]["step_pts"], c["base"]["buy"]["take"], c["base"]["buy"]["take_pts"],
        c["base"]["sell"]["step"], c["base"]["sell"]["step_pts"], c["base"]["sell"]["take"], c["base"]["sell"]["take_pts"]))
    cp = c["closed_periods"]
    L.append("  closed periods of the tape (gaps over 30 min inside a week): %d, median %.1f h, %.0f hours in all; weekend gaps %d" % (
        cp["inside"], cp["inside_med_h"] or 0, cp["inside_hours"], cp["weekend"]))
    for s in ("long", "short"):
        k = c["ctr"][s]
        a = c["adx"][s]
        L.append("  %-5s rows applied %d (rejected step %d, take %d; distinct steps %d, vol_ratio median %s) | ADX episodes %d, trending rows %d of %d"
                 " (%.1f pct), trending hours %d of %d (%.1f pct), flat hours %d of which ADX-blocked %d (%.1f pct)" % (
                     s, k["rows_applied"], k["rej_step"], k["rej_take"], a["steps_distinct"], _f(a["vr_med"], 2), k["adx_episodes"],
                     c["rows"][s]["trend"], c["rows"][s]["n"], 100.0 * (a["trend_share_rows"] or 0), a["trend_hours"], a["hours"],
                     100.0 * (a["trend_share_hours"] or 0), a["flat_hours"], a["flat_trend_hours"], 100.0 * (a["flat_blocked_share"] or 0)))
        L.append("        vol-candle blocks: first orders %d, adds %d | spread blocks %d | market-closed refusals open %d add %d take %d | "
                 "gap events %d (baskets %d), ladders %d, rung fills %d | opens %d adds %d" % (
                     k["vol_block_open"], k["vol_block_add"], k["spr_block"], k["closed_open"], k["closed_add"], k["closed_tp"], k["gap_events"],
                     k["gap_baskets"], k["ladders"], k["rung_fills"], k["opens"], k["adds"]))
    for b in BOUNDS:
        L.append("  swap charged %s: long %.2f (closed baskets %.2f + open at the end %.2f), short %.2f" % (
            b, c["swap"][b]["long"]["total"], c["swap"][b]["long"]["closed"], c["swap"][b]["long"]["terminal"], c["swap"][b]["short"]["total"]))
    for s, v in (c.get("swap_check") or {}).items():
        L.append("  swap check %s: same path with swap on %s, %d baskets, machine swap %s vs post-hoc %.2f, max |diff| per basket %s, "
                 "within cents rounding %s of %d" % (s, v["same_path"], v["baskets"], _f(v["machine_swap"], 2), v["post_swap"],
                                                     _f(v["max_abs_diff"], 3), v["within_rounding"], v["baskets"]))
    for arm in ("buy", "two"):
        A = c["arms"][arm]
        r = A[MAIN_BOUND]["lev"]["20"]
        L.append("  %-9s trades %d orders %d (deep >=10 knees %d, max knees %d): income %.0f (price closed %.0f, swap %.0f) floor 1:20 %.0f "
                 "yearly %s floor at %s" % (ARM_NAME[arm], A["trades"], A["orders"], A["deep"], A["kmax"], r["income"], A["price_closed"],
                                            A[MAIN_BOUND]["swap"], r["floor"], _f(r["yearly"]), r["floor_at"]))
    return "\n".join(L)


# ----------------------------------------------------------------------------- the full study
def win_cache(a_day: str = A_DAY, b_day: str = B_DAY) -> str:
    """The cache folder of a window: the default window keeps logs/t654 (the T-654 report), any other window its own sub-folder."""
    return CACHE if (a_day, b_day) == (A_DAY, B_DAY) else os.path.join(CACHE, "win_%s_%s" % (a_day, b_day))


def tape_audit(a_ns: int, b_ns: int) -> list:
    """Per month of the window: is the file finished (a .quality.json beside it - tick_files refuses otherwise) and dense (traded
    weekdays, traded hours per traded day, ticks per traded hour, the last tick against the month's last weekday, the longest gap,
    Dukascopy's bad_data_percent). A month is flagged THIN under 18 traded weekdays, under 200 ticks per traded hour or with the last
    tick more than 4 days before the month's end (holidays included in that slack)."""
    import pyarrow.parquet as pq
    out = []
    for p in tick_files(a_ns, b_ns):
        t = pq.read_table(p, columns=["time"]).column("time").cast("int64").to_numpy()
        m = re.search(r"_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", os.path.basename(p))
        e_ns = _ns(m.group(2))
        with io.open(p + ".quality.json", encoding="utf-8") as f:
            q = json.load(f)
        s_ = t // 10 ** 9
        days = np.unique(s_ // 86400)
        tdays = int((((days + 3) % 7) <= 4).sum())
        hrs = int(np.unique(s_ // 3600).size)
        tail_d = (e_ns // 10 ** 9 - int(s_[-1])) / 86400.0 if t.size else None
        thin = tdays < 18 or (t.size / max(hrs, 1)) < 200 or (tail_d is not None and tail_d > 4.0)
        out.append({"month": m.group(1)[:7], "ticks": int(t.size), "tdays": tdays, "hours": hrs, "h_per_day": hrs / max(tdays, 1),
                    "ticks_per_h": t.size / max(hrs, 1), "last": _day(int(s_[-1])) if t.size else None, "tail_d": tail_d,
                    "max_gap_h": float(np.diff(s_).max() / 3600.0) if t.size > 1 else None, "bad_pct": q.get("bad_data_percent"),
                    "monotone": bool(np.all(np.diff(t) >= 0)), "thin": bool(thin), "file": os.path.basename(p)})
    return out


def daily_logvol(bars, a_ns: int, b_ns: int) -> float | None:
    """sd of the day-to-day log change of the last BID H1 close of each server day inside [a, b) (own construction, used only to
    compare windows with one another - the reader of T-654 named the k calibration gap, correction 6)."""
    t = bars["time"].to_numpy()
    c = bars["close"].to_numpy()
    k = (t >= a_ns // 10 ** 9) & (t < b_ns // 10 ** 9)
    t, c = t[k], c[k]
    if t.size < 3:
        return None
    d = t // 86400
    last = np.r_[np.flatnonzero(np.diff(d)), d.size - 1]
    return float(np.std(np.diff(np.log(c[last])), ddof=1))


def study(log=print, a_day: str = A_DAY, b_day: str = B_DAY, syms=LEGS, h1: bool = True, sens: bool = False) -> dict:
    a_ns, b_ns = _ns(a_day), _ns(b_day)
    cache = win_cache(a_day, b_day)
    t0 = time.time()
    sc = scales(log=log)
    tape = read_tape(a_ns - WARM_S * 10 ** 9, b_ns, log=log)
    bars = h1_bars(tape["tn"], tape["bid"])
    i0 = int(np.searchsorted(tape["tn"], a_ns))
    cp = closed_periods(tape["tn"][i0:])
    os.makedirs(cache, exist_ok=True)
    meta = {"files": tape["files"], "raw_spread": tape["raw_spread"], "ticks_window": int(tape["tn"].size - i0), "bars": len(bars),
            "bars_from": _day(bars["time"].iloc[0]), "closed_periods": cp, "scale": {k: v for k, v in sc.items() if not k.startswith("_")},
            "spread_med_q": float(np.median(tape["ask"][i0:] - tape["bid"][i0:])), "window": [a_day, b_day]}
    if sens:
        meta["tape_audit"] = tape_audit(a_ns - WARM_S * 10 ** 9, b_ns)
        meta["dvol"] = {"%s..%s" % (x, y): daily_logvol(bars, _ns(x), _ns(y)) for x, y in ((a_day, B_DAY), (B_DAY, b_day), (a_day, b_day))}
        meta["price_end"] = float(tape["bid"][-1])
        meta["price_at"] = {d_: float(tape["bid"][max(0, int(np.searchsorted(tape["tn"], _ns(d_))) - 1)]) for d_ in (a_day, B_DAY, b_day)}
    cells = {}
    for sym in syms:
        c = config_cell(sym, tape, bars, sc, a_ns, b_ns, log=log, sens=sens)
        cells[sym] = c
        with io.open(os.path.join(cache, "cfg_%s.json" % sym), "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=1, default=str)
    del tape
    fx = fx_rows(a_day, b_day, log=log)
    R = {"meta": meta, "cells": cells, "fx": fx, "wall_s": None}
    if h1:
        R["h1"] = h1_toy(sc, a_day, b_day, log=log)
    R["wall_s"] = time.time() - t0
    with io.open(os.path.join(cache, "study.json"), "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1, default=str)
    log("[t654] study %s..%s done in %.0f s -> %s" % (a_day, b_day, time.time() - t0, cache))
    return R


def load_study(cache: str = CACHE) -> dict:
    with io.open(os.path.join(cache, "study.json"), encoding="utf-8") as f:
        return json.load(f)


# ----------------------------------------------------------------------------- scoring and rendering
def yr(c: dict, arm: str, bound: str = MAIN_BOUND, lev: int = MAIN_LEV):
    return c["arms"][arm][bound]["lev"][str(lev)]["yearly"]


def word(x, ref):
    if x is None or ref is None:
        return "-"
    if abs(x - ref) <= TIE * abs(ref):
        return "tie"
    return "won" if x > ref else "lost"


def in_crash(day) -> bool:
    return day is not None and CRASH[0] <= day < CRASH[1]


def score(R: dict) -> list:
    C, fx, h1 = R["cells"], R["fx"], R["h1"]
    out = []
    mb = _med([yr(C[l], "buy") for l in LEGS])
    mfx = _med([fx[l]["yearly"] for l in LEGS])
    out.append(("U1", mb is not None and mfx is not None and mb > mfx,
                "median buy-only yearly %s (1:20, 7/wk; 5/wk %s) vs the median single FX leg %s (portfolio %s)" % (
                    _f(mb), _f(_med([yr(C[l], "buy", "5/wk") for l in LEGS])), _f(mfx), _f(fx["_portfolio"]["yearly"]))))
    sh = [C[l]["adx"]["long"]["trend_share_rows"] for l in LEGS]
    fb = [C[l]["adx"]["long"]["flat_blocked_share"] for l in LEGS]
    out.append(("U2", (_med(sh) or 0) > 0.30,
                "ADX trending share of the H1 rows (the hours a flat side is blocked; one number for all configs - ADX reads only the bars) "
                "median %s (range %s..%s); of the hours the buy side WAS flat, ADX-blocked median %s (mechanical: a flat side outside a "
                "trend reopens on the next tick). The reason in brackets is NOT supported: the FX legs' own mid tapes show 0.335..0.413 "
                "(logs/t653 cells)" % (_f(_med(sh)), _f(min(sh)), _f(max(sh)), _f(_med(fb)))))
    n3 = sum(1 for l in LEGS if in_crash(C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]["floor_at"]))
    out.append(("U3", n3 >= 5, "buy-only floor date (1:20, 7/wk) inside %s..%s on %d of 7: %s" % (
        CRASH[0], CRASH[1], n3, " ".join("%s %s" % (l, C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]["floor_at"]) for l in LEGS))))
    mt = _med([yr(C[l], "two") for l in LEGS])
    mib = _med([C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]["income"] for l in LEGS])
    mit = _med([C[l]["arms"]["two"][MAIN_BOUND]["lev"]["20"]["income"] for l in LEGS])
    nless = sum(1 for l in LEGS if (yr(C[l], "two") or -9) < (yr(C[l], "buy") or -9))
    out.append(("U4", mt is not None and mb is not None and mt < mb,
                "median yearly two-sided %s vs buy-only %s (two below buy on %d of 7); median income two %.0f vs buy %.0f" % (
                    _f(mt), _f(mb), nless, mit or 0, mib or 0)))
    mh = _med([h1[l]["buy"]["yearly"] for l in LEGS])
    rel = abs(mb - mh) / abs(mh) if (mb is not None and mh) else None
    per = [abs(yr(C[l], "buy") - h1[l]["buy"]["yearly"]) / abs(h1[l]["buy"]["yearly"]) for l in LEGS
           if yr(C[l], "buy") is not None and h1[l]["buy"]["yearly"]]
    out.append(("U5", rel is not None and rel > 0.25,
                "median buy-only yearly replica %s vs T-638 H1 toy %s on the same window: |d| / |toy| = %s; per config the median "
                "|d| / |toy| %s, over 0.25 on %d of %d" % (_f(mb), _f(mh), _f(rel), _f(_med(per)), sum(1 for x in per if x > 0.25), len(per))))
    HP = R.get("h1_path")
    if HP:
        mp = _med([HP[l]["buy"]["yearly"] for l in LEGS])
        pid, hit, why = out[-1]
        out[-1] = (pid, hit, why + ". The reason in brackets is NOT established: the same replica on an H1 path gives median %s, so the "
                   "gap splits into mechanics %s (H1 path - toy) and path %s (ticks - H1 path), the same size and opposite in sign" % (
                       _f(mp), _f(mp - mh), _f(mb - mp)))
    return out


def verdict_tables(R: dict) -> list:
    import verdict_table as VT
    wa, wb = (R.get("meta") or {}).get("window") or (A_DAY, B_DAY)
    L = []
    for l in LEGS:
        f = R["fx"][l]
        ctrl = ("control", {"net_profit_liquidation": f["income"], "equity_max_drawdown": f["floor"], "trades": f["trades"], "cycles": f["trades"]},
                [{"profit": f["closed"], "closed": True, "close_time": wb}, {"profit": f["terminal"], "closed": False, "open_time": None}])
        rows = [ctrl]
        c = R["cells"][l]
        for arm in ("buy", "two"):
            for lev in LEVS:
                m = c["arms"][arm][MAIN_BOUND]["lev"][str(lev)]
                rows.append(("%s 1:%d" % ({"buy": "B", "two": "2"}[arm], lev),
                             {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": c["arms"][arm]["trades"],
                              "cycles": c["arms"][arm]["trades"]},
                             [{"profit": m["closed"], "closed": True, "close_time": wb}, {"profit": m["terminal"], "closed": False, "open_time": None}]))
        L.append(VT.render(rows, date_to=wb, deposit=1e18,
                           title="%s config on US500 %s..%s: replica arm x margin (B buy-only, 2 two-sided; swap 7/wk) against its OWN real FX leg "
                                 "(engine document cut to the window, both sides); money: index in USD at M = %.2f index lots per FX lot, FX in USD "
                                 "at the card's lots - read the ratio and the word, the d columns compare scales. %s" % (
                                     l, wa, wb, c["M"], "DEBT T-645")))
    return L


def judge_words(R: dict) -> list:
    import leg_or_law as LL
    C, fx = R["cells"], R["fx"]
    rows = [LL.judge({l: (yr(C[l], "buy") or float("nan")) - (fx[l]["yearly"] or float("nan")) for l in LEGS}, material=MATERIAL,
                     name="B idx vs own FX leg"),
            LL.judge({l: (yr(C[l], "two") or float("nan")) - (fx[l]["yearly"] or float("nan")) for l in LEGS}, material=MATERIAL,
                     name="2 idx vs own FX leg"),
            LL.judge({l: (yr(C[l], "two") or float("nan")) - (yr(C[l], "buy") or float("nan")) for l in LEGS}, material=MATERIAL,
                     name="2 idx vs B idx"),
            LL.judge({l: (yr(C[l], "buy") or float("nan")) - (R["h1"][l]["buy"]["yearly"] or float("nan")) for l in LEGS}, material=MATERIAL,
                     name="B replica vs B H1 toy")]
    return rows


def render(R: dict, now: str = "", mini_txt: str = "") -> str:
    import leg_or_law as LL
    C, fx, h1, meta = R["cells"], R["fx"], R["h1"], R["meta"]
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t654_index_replica.py --report (cache logs/t654/study.json from --run), %s by date; the machine "
         "scripts/t653_toy_fidelity.py imported unedited (pair_run, build_rows, side_geo; stage S5 flags); ticks %s/%s_*.parquet "
         "(%s .. %s, %d files, re-quantized to 0.1); scale scripts/t638_index_toy.scale_of (mid rule); configs and FX documents "
         "logs/t614_farm_pool/t629/<SYM>_noop_2015-01-20_2022-05-01.farm.json.gz via t653.sources / t629_side_burden.window_leg; money "
         "t629_side_burden.row (t508 _row_of, piggy machine mode tp, stop-out 50)." % (
             now, TICKS, FEED, meta["files"][0][13:23], meta["files"][-1][24:34], len(meta["files"])),
         "T-654 THE FAITHFUL TOY ON US500 TICKS: the T-653 replica with the 7 live-leg champion configs transplanted, %s..%s, against "
         "the real FX engine documents of the same window. %s" % (A_DAY, B_DAY, DEBT), ""]
    L.append("0. RULES (the docstring of the script, restated): window %s..%s server time, H1 rows from the re-quantized BID ticks per "
             "server hour (traded hours only) with the warmup from %s (400 x 60 min before); scale k = US500 early-span sd of daily log "
             "change %.5f x price %.1f at %s / the leg's early-era daily vol in pips; one card pip = k index points (machine point k / 10), "
             "so steps, takes, add-ons, gap thresholds, vol-candle size and max spread all scale by k, the rows then rescale by the "
             "index ATR; lots in FX lots x M (same USD per transplanted pip as the leg's first knee per pip); swap mode 5 long -8.6 / "
             "short -1.8 percent a year on a 360-day year at the 00:00 server rollovers Mon-Fri, 7/wk (Thursday x3) and 5/wk bounds, "
             "accrued into the floating; commission the engine's FX default; margin lots x price / leverage at 1:10 / 1:20 / 1:50, "
             "two-sided the larger side; closed periods = the tape's own (%d gaps over 30 min inside a week, median %.1f h) + the "
             "23:55-00:05 server window; per-side walk (sides independent)." % (
                 A_DAY, B_DAY, meta["bars_from"], meta["scale"]["sd_log"], meta["scale"]["p0"], A_DAY, meta["closed_periods"]["inside"],
                 meta["closed_periods"]["inside_med_h"] or 0))
    L.append("   tape: %d ticks in the window, median raw spread %.3f, median re-quantized spread %.2f index points; %d H1 bars incl. warmup" % (
        meta["ticks_window"], meta["raw_spread"] or 0, meta["spread_med_q"], meta["bars"]))
    if R.get("sessions"):
        L.append("   sessions of the tape per year (server time; traded hours per traded day, usual first..last traded hour, ticks inside "
                 "23:55-00:05): " + "; ".join("%s %.1f h %02d..%02d %d" % (y, v["hours_per_day"], v["first_hour"], v["last_hour"], v["closed_ticks"])
                                              for y, v in R["sessions"].items()))
    L.append("")
    if mini_txt:
        L += ["1. " + mini_txt, ""]
    L.append("2. THE TRANSPLANT per config (k index points per card pip; base step / take in pips and in index points; M index lots per FX lot)")
    L.append("config   dvol early  k       M      lot1 idx | buy step take (pts)        | sell step take (pts)       | rows trend pct | machine s")
    for l in LEGS:
        c = C[l]
        b, s = c["base"]["buy"], c["base"]["sell"]
        L.append("%-7s  %7.1f  %6.3f  %6.2f  %6.3f   | %3d %3d (%6.2f %6.2f)      | %3d %3d (%6.2f %6.2f)      | %5.1f          | %5.0f" % (
            l, meta["scale"]["dvol_early"][l], c["k"], c["M"], b["lot0_idx"], b["step"], b["take"], b["step_pts"], b["take_pts"], s["step"], s["take"],
            s["step_pts"], s["take_pts"], 100.0 * (c["adx"]["long"]["trend_share_rows"] or 0), c["run_s"]))
    L.append("")
    L.append("3. SUMMARY TABLE (config x arm, 1:20, swap 7/wk; 5/wk in brackets): yearly = income per year / piggy floor; won/lost/tie against "
             "the config's OWN real FX leg (tie band 2 percent); both halves and trades printed; the per-config verdict tables are section 7")
    L.append("config  arm        yearly (5/wk)     income   price    swap     floor  floor at    trades orders | FX leg yearly  income   floor  floor at    trades | word")
    for l in LEGS:
        c, f = C[l], fx[l]
        for arm in ("buy", "two", "sell"):
            A = c["arms"][arm]
            m = A[MAIN_BOUND]["lev"]["20"]
            L.append("%-7s %-9s %7s (%7s) %8.0f %8.0f %7.0f %8.0f  %-10s %6d %6d | %8s %8.0f %7.0f  %-10s %6d | %s" % (
                l, ARM_NAME[arm], _f(m["yearly"]), _f(yr(c, arm, "5/wk")), m["income"], A["price_closed"], A[MAIN_BOUND]["swap"], m["floor"],
                m["floor_at"], A["trades"], A["orders"], _f(f["yearly"]), f["income"], f["floor"], f["floor_at"], f["trades"],
                word(m["yearly"], f["yearly"]) if arm != "sell" else "(reference)"))
    p = fx["_portfolio"]
    mfx = _med([fx[l]["yearly"] for l in LEGS])
    L.append("FX 7-leg portfolio (t508._joint_leg, one account): income %.0f floor %.0f yearly %s trades %d orders %d floor at %s; "
             "median single FX leg yearly %s" % (p["income"], p["floor"], _f(p["yearly"]), p["trades"], p["orders"], p["floor_at"], _f(mfx)))
    for arm in ("buy", "two"):
        ws = [word(yr(C[l], arm), fx[l]["yearly"]) for l in LEGS]
        L.append("%-9s median yearly %s (5/wk %s; 1:10 %s, 1:50 %s); against its own FX leg won %d lost %d tie %d; against the median FX leg %s: %s" % (
            ARM_NAME[arm], _f(_med([yr(C[l], arm) for l in LEGS])), _f(_med([yr(C[l], arm, "5/wk") for l in LEGS])),
            _f(_med([yr(C[l], arm, MAIN_BOUND, 10) for l in LEGS])), _f(_med([yr(C[l], arm, MAIN_BOUND, 50) for l in LEGS])),
            ws.count("won"), ws.count("lost"), ws.count("tie"), _f(mfx), word(_med([yr(C[l], arm) for l in LEGS]), mfx)))
    L.append("")
    L.append("4. THE LEVERAGE SWEEP AND THE SWAP BOUND (yearly per config; the floor halves: 1:10 / 1:20 / 1:50, swap 7/wk | 5/wk at 1:20 | "
             "1:20 without the swap accrual in the floating)")
    L.append("config  arm        1:10     1:20     1:50   | 5/wk 1:20 | no accrual | floor 1:10 / 1:20 / 1:50")
    for l in LEGS:
        for arm in ("buy", "two"):
            A = C[l]["arms"][arm][MAIN_BOUND]
            L.append("%-7s %-9s %7s  %7s  %7s   | %8s  | %9s  | %.0f / %.0f / %.0f" % (
                l, ARM_NAME[arm], _f(A["lev"]["10"]["yearly"]), _f(A["lev"]["20"]["yearly"]), _f(A["lev"]["50"]["yearly"]),
                _f(yr(C[l], arm, "5/wk")), _f(A["noaccrual_20"]["yearly"]), A["lev"]["10"]["floor"], A["lev"]["20"]["floor"], A["lev"]["50"]["floor"]))
    L.append("")
    L.append("5. THE GATES ON THE INDEX per config (buy side | sell side): ADX trending share of the H1 rows, ADX-blocked share of the hours the side was "
             "flat, rows rejected (step / take), vol-candle blocks (first orders / adds), gap ladders, market-closed refusals")
    for l in LEGS:
        c = C[l]
        parts = []
        for s in ("long", "short"):
            k, a = c["ctr"][s], c["adx"][s]
            parts.append("trend %.1f pct, flat-blocked %.1f pct, rej %d/%d, vol %d/%d, gaps %d ladders %d, closed %d/%d/%d" % (
                100.0 * (a["trend_share_rows"] or 0), 100.0 * (a["flat_blocked_share"] or 0), k["rej_step"], k["rej_take"], k["vol_block_open"],
                k["vol_block_add"], k["gap_events"], k["ladders"], k["closed_open"], k["closed_add"], k["closed_tp"]))
        L.append("%-7s %s | %s" % (l, parts[0], parts[1]))
    fxs = []
    for l in LEGS:
        p_ = os.path.join(T.CACHE, "cell_%s_mid.json" % l)
        if os.path.exists(p_):
            with io.open(p_, encoding="utf-8") as f:
                d = json.load(f)
            st = d["stages"][list(d["stages"])[-1]]["rows"]["long"]
            fxs.append("%s %.1f" % (l, 100.0 * st["trend_rows"] / st["rows"]))
    L.append("   reference: the ADX trending share of the H1 rows on the FX legs' own mid tapes (logs/t653 cells, 2015-01-20..2022-05-01, 24-hour "
             "bars): %s" % " ".join(fxs))
    L.append("")
    L.append("6. U5: the tick replica against the T-638 H1 toy (scripts/t638_index_toy.run_cell, the same window, the same k, natural bar order) - "
             "buy-only and two-sided yearly at 1:20, 7/wk; the H1 toy has nominal bases, no gates, no gap ladder, lots unrounded, no commission")
    L.append("   (decomposed: income and floor of the buy-only arm; the toy's money is at its own lot rule 0.10 USD per pip per 0.01 lot, the "
             "replica's at the leg's own first knee - identical for USD-quoted legs, within 0.84-1.14 of it for the CAD / CHF / JPY legs)")
    L.append("config   replica buy  H1 toy buy  |d|/|toy| | income replica / toy | floor replica / toy | replica two  H1 toy two | trades replica / toy | floor at replica / toy")
    for l in LEGS:
        rb, hb = yr(C[l], "buy"), h1[l]["buy"]["yearly"]
        m = C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]
        L.append("%-7s  %10s  %10s  %8s  | %8.0f / %8.0f   | %8.0f / %8.0f  | %10s  %9s | %6d / %6d      | %s / %s" % (
            l, _f(rb), _f(hb), _f(abs(rb - hb) / abs(hb) if (rb is not None and hb) else None), m["income"], h1[l]["buy"]["income"], m["floor"],
            h1[l]["buy"]["floor"], _f(yr(C[l], "two")), _f(h1[l]["two"]["yearly"]), C[l]["arms"]["buy"]["trades"], h1[l]["buy"]["trades"],
            m["floor_at"], h1[l]["buy"]["floor_at"]))
    ni = sum(1 for l in LEGS if C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]["income"] > h1[l]["buy"]["income"])
    nf = sum(1 for l in LEGS if C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]["floor"] < h1[l]["buy"]["floor"])
    L.append("   which half moved: the replica's buy-only income is higher than the toy's on %d of 7, its floor lower on %d of 7; the toy's "
             "median yearly is near zero, so |d| / |toy| is large by construction - the absolute gap of the medians is %s" % (
                 ni, nf, _f((_med([yr(C[x], "buy") for x in LEGS]) or 0) - (_med([h1[x]["buy"]["yearly"] for x in LEGS]) or 0))))
    HP = R.get("h1_path")
    if HP:
        L.append("   PATH OR MECHANICS: the SAME replica machine on an H1 path of the same bars (t653.bar_tape, 4 pseudo ticks per bar; the M1 "
                 "vol candle cannot fire there) - buy-only yearly at 1:20, 7/wk; path = ticks - H1 path, mechanics = H1 path - the T-638 toy")
        L.append("config   ticks    H1 path  T-638 toy |  path   mechanics | H1-path income / floor / trades / floor at")
        for l in LEGS:
            t_, p_, h_ = yr(C[l], "buy"), HP[l]["buy"]["yearly"], h1[l]["buy"]["yearly"]
            L.append("%-7s %7s  %7s  %7s   | %6s  %6s    | %.0f / %.0f / %d / %s" % (
                l, _f(t_), _f(p_), _f(h_), _f(t_ - p_ if None not in (t_, p_) else None), _f(p_ - h_ if None not in (p_, h_) else None),
                HP[l]["buy"]["income"], HP[l]["buy"]["floor"], HP[l]["buy"]["trades_n"], HP[l]["buy"]["floor_at"]))
        mt_, mp_, mh_ = _med([yr(C[x], "buy") for x in LEGS]), _med([HP[x]["buy"]["yearly"] for x in LEGS]), _med([h1[x]["buy"]["yearly"] for x in LEGS])
        L.append("   medians: ticks %s, H1 path %s, T-638 toy %s; the median config's gap splits into path %s and mechanics %s" % (
            _f(mt_), _f(mp_), _f(mh_), _f(mt_ - mp_), _f(mp_ - mh_)))
    L.append("")
    L.append("7. VERDICT TABLES (scripts/verdict_table.py), one per config, control = its own real FX leg on the same window")
    L.append("")
    L += verdict_tables(R)
    L.append("8. THE WORD ACROSS CONFIGS (scripts/leg_or_law.py, material %.2f of yearly; effect per config = yearly at 1:20, 7/wk: "
             "B idx vs own FX leg = buy-only replica - its real FX leg; 2 idx vs own FX leg = two-sided replica - its FX leg; 2 idx vs B idx = "
             "two-sided - buy-only on the replica; B replica vs B H1 toy = buy-only replica - the T-638 H1 toy). The 7 configs share ONE "
             "US500 path, so the sign test's independence is generous (ГРАНИЦА КОРПУСА)" % MATERIAL)
    L.append(LL.render(judge_words(R)))
    L.append("")
    L.append("9. PREDICTIONS (written 03.11.2026 17:02 before any number, docs/tasks.yaml T-654 predict_1103)")
    sc = score(R)
    for (pid, p, txt), (_pid, hit, why) in zip(PRED, sc):
        L.append("  %s p=%.2f %s -> %s: %s" % (pid, p, txt, "HIT" if hit else "MISSED", why))
    L.append("")
    L.append("10. CAVEATS")
    L.append("  * " + DEBT + ". Every number above carries it.")
    L.append("  * DEBT T-645 (the tick feed): the engine adds at most one order per tick, so the depth a basket reaches in a fast fall "
             "depends on the tick density of the feed - section 6 shows the same machine on 4 points an hour reaching a 3 to 60 times "
             "higher yearly on 4 configs (EURCAD, GBPCAD, NZDCHF, NZDUSD); Dukascopy's US500 density (5.8 million ticks in 2020-03, "
             "0.16-0.35 million a month in 2017-04..11) is "
             "not Robo's, and Robo's tick stream is a terminal fact T-645 owns.")
    L.append("  * DEBT T-654: the reader's recount (accept item 4) is not done; nothing goes to FINDINGS before it.")
    L.append("  * ГРАНИЦА КОРПУСА: one US500 path; the 7 configs share every date of it, so 7 configs are not 7 observations; the swap rates "
             "are today's (2026-10-09) applied to 2015-2020 prices; Dukascopy's prices, spreads and sessions are not Robo's, and Robo's own "
             "2015-2020 index history does not exist on this machine.")
    L.append("  * ГРАНИЦА КОРПУСА: the FX comparator documents carry their own spread and swap book (the T-629 mid controls); the index "
             "side pays the re-quantized Dukascopy spread and the mode-5 swap; neither side has restart slippage.")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- the window option's report (T-654 mid extension)
def _yr_sens(c: dict, arm: str, pct: str, acc: bool = True):
    if pct == "-8.6":
        return yr(c, arm) if acc else c["arms"][arm][MAIN_BOUND]["noaccrual_%d" % MAIN_LEV]["yearly"]
    return c["sens"][pct][arm]["acc" if acc else "noacc"]["yearly"]


def _row_sens(c: dict, arm: str, pct: str) -> dict:
    return c["arms"][arm][MAIN_BOUND]["lev"][str(MAIN_LEV)] if pct == "-8.6" else c["sens"][pct][arm]["acc"]


def score_mid(R: dict, old) -> list:
    C, fx = R["cells"], R["fx"]
    wa, wb = R["meta"]["window"]
    mb = _med([yr(C[l], "buy") for l in LEGS])
    mfx = _med([fx[l]["yearly"] for l in LEGS])
    pf = fx["_portfolio"]["yearly"]
    mna = _med([_yr_sens(C[l], "buy", "-8.6", False) for l in LEGS])
    out = [("W1", mb is not None and pf is not None and mb > pf,
            "median buy-only yearly %s (1:20, 7/wk, swap accrued; FX documents' convention %s) vs the FX 7-leg portfolio %s" % (_f(mb), _f(mna), _f(pf))),
           ("W2", mb is not None and mfx is not None and mb < mfx,
            "median buy-only yearly %s vs the median single FX leg %s (FX documents' convention %s)" % (_f(mb), _f(mfx), _f(mna)))]
    if old:
        mo = _med([yr(old["cells"][l], "buy") for l in LEGS])
        out.append(("W3", mb is not None and mo is not None and mb - mo > 0.02,
                    "median buy-only yearly %s on %s..%s vs %s on %s..%s: change %s (needs more than +0.020); decomposed per config in "
                    "section 8" % (_f(mb), wa, wb, _f(mo), A_DAY, B_DAY, _f(mb - mo))))
    else:
        out.append(("W3", False, "the default-window study logs/t654/study.json is missing - not scored"))
    ws = [word(yr(C[l], "buy"), fx[l]["yearly"]) for l in LEGS]
    wt = [word(yr(C[l], "two"), fx[l]["yearly"]) for l in LEGS]
    out.append(("W4", ws.count("won") <= 4,
                "buy-only against its own FX leg won %d lost %d tie %d (%s); two-sided won %d lost %d tie %d" % (
                    ws.count("won"), ws.count("lost"), ws.count("tie"), " ".join("%s %s" % (l, w) for l, w in zip(LEGS, ws)),
                    wt.count("won"), wt.count("lost"), wt.count("tie"))))
    return out


def render_window(R: dict, now: str = "", mini_txt: str = "", old=None) -> str:
    import leg_or_law as LL
    C, fx, meta = R["cells"], R["fx"], R["meta"]
    wa, wb = meta["window"]
    yrs = (_ns(wb) - _ns(wa)) / 1e9 / YEAR
    cache_rel = os.path.relpath(win_cache(wa, wb), ROOT).replace(os.sep, "/")
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t654_index_replica.py --window %s %s --report (cache %s/study.json from --run --window), %s by date; "
         "the machine scripts/t653_toy_fidelity.py imported unedited (pair_run, build_rows, side_geo; stage S5 flags); ticks %s/%s_*.parquet "
         "(%s .. %s, %d files, re-quantized to 0.1; every month audited in section 1); scale scripts/t638_index_toy.scale_of (mid rule, "
         "pre-window vol); configs and the UNCUT FX documents logs/t614_farm_pool/t629/<SYM>_noop_2015-01-20_2022-05-01.farm.json.gz via "
         "t653.sources / t629_side_burden.window_leg; money t629_side_burden.row (t508 _row_of, piggy machine mode tp, stop-out 50); the "
         "2015-01-20..2020-07-01 numbers of section 8 from logs/t654/study.json (the T-654 report)." % (
             wa, wb, cache_rel, now, TICKS, FEED, meta["files"][0][13:23], meta["files"][-1][24:34], len(meta["files"])),
         "T-654 EXTENSION TO THE WHOLE MID ERA: US500 on the faithful replica, the 7 live-leg configs transplanted, %s..%s (%.2f years), "
         "against the real FX engine documents of the same window UNCUT. %s" % (wa, wb, yrs, DEBT), ""]
    L.append("0. RULES: those of docs/reports/T654_index_replica.txt section 0 unchanged (point = k / 10 with k from the pre-window vol, lots "
             "x M, swap mode 5 post hoc at long -8.6 / short -1.8 percent, 7/wk and 5/wk bounds, accrued into the floating; commission the "
             "engine's FX default; margin 1:10 / 1:20 / 1:50, two-sided the larger side; the tape's own closed periods + 23:55-00:05; per-side "
             "walk); only the window end moves to %s. Both sides of the comparison end on the same hour: the FX documents' window is the "
             "same (no cut, no carried floating: window_leg starts and ends where the document does), and BOTH mark the baskets still "
             "open at the end at their floating (liquidation income = closed + the end mark; section 4 states the marks). Added on the "
             "reader's corrections (docs/reports/T654_reader_recount.txt): the median under the FX documents' swap convention (swap "
             "booked only at the close, the floating without it - correction 5) next to the accrued one; the historical long-swap "
             "sensitivity -6.0 / -4.3 / 0 (short kept at -1.8; correction 2); the k calibration gap in numbers (correction 6)." % wb)
    L.append("   tape: %d ticks in the window, median raw spread %.3f, median re-quantized spread %.2f index points; %d H1 bars from %s (warmup); "
             "closed periods inside a week %d (median %.1f h)" % (meta["ticks_window"], meta["raw_spread"] or 0, meta["spread_med_q"], meta["bars"],
                                                                  meta["bars_from"], meta["closed_periods"]["inside"],
                                                                  meta["closed_periods"]["inside_med_h"] or 0))
    pa = meta.get("price_at") or {}
    L.append("   US500 bid: %s at %s, %s at %s, %s at %s (the last tick of the tape before each date)" % (
        _f(pa.get(wa), 1), wa, _f(pa.get(B_DAY), 1), B_DAY, _f(pa.get(wb), 1), wb))
    dv = meta.get("dvol") or {}
    d_old, d_new = dv.get("%s..%s" % (wa, B_DAY)), dv.get("%s..%s" % (B_DAY, wb))
    L.append("   k calibration (reader correction 6): k uses the T-638 early-span sd_log %.5f (2013-05..2014-12, UTC H1 bars). Own construction "
             "(last BID H1 close per server day) inside the windows: %s; post-cut part / old window = %s. The reader measured the in-window "
             "vol at x1.71 the calibration span on T-638's construction (2015-01..2020-07), so the index grid stands about that much tighter "
             "in vol units than its FX leg's; shown harmless to the word within k x2 on 3 configs there (not re-run here)" % (
                 meta["scale"]["sd_log"], "; ".join("%s %s" % (k_, _f(v, 5)) for k_, v in dv.items()),
                 _f(d_new / d_old if (d_old and d_new) else None, 2)))
    L.append("")
    TA = meta.get("tape_audit") or []
    L.append("1. THE TAPE, month by month (finished = a .quality.json beside the parquet, refused otherwise; THIN = under 18 traded weekdays, "
             "under 200 ticks per traded hour, or the last tick more than 4 days before the month's end). Columns: month, ticks, traded "
             "weekdays, traded hours per traded day, ticks per traded hour, last tick day, longest gap h, Dukascopy bad_data_percent, "
             "monotone, flag")
    for r in TA:
        L.append("   %s %9d %2d %5.1f %6.0f %s %5.1f %6s %s %s" % (
            r["month"], r["ticks"], r["tdays"], r["h_per_day"], r["ticks_per_h"], r["last"], r["max_gap_h"] or 0, _f(r["bad_pct"], 1),
            "mono" if r["monotone"] else "NOT-MONO", "THIN" if r["thin"] else "ok"))
    nthin = sum(1 for r in TA if r["thin"])
    L.append("   %d months, %d flagged THIN%s; 2015-05..2018-04 carry the 14-15 traded hours a day of the Dukascopy session (bad_data_percent "
             "20-83 there counts the hours outside it), as in the T-654 report" % (
                 len(TA), nthin, (": " + " ".join(r["month"] for r in TA if r["thin"])) if nthin else ""))
    L.append("")
    if mini_txt:
        L += ["2. " + mini_txt, ""]
    L.append("3. SUMMARY TABLE (config x arm, 1:20, swap 7/wk accrued; 5/wk in brackets): yearly = liquidation income per year / piggy floor; "
             "won/lost/tie against the config's OWN real FX leg (uncut document, tie band 2 percent); both halves and trades printed; the "
             "per-config verdict tables are section 9")
    L.append("config  arm        yearly (5/wk)     income   price    swap     floor  floor at    trades orders | FX leg yearly  income   floor  "
             "floor at    trades | word")
    for l in LEGS:
        c, f = C[l], fx[l]
        for arm in ("buy", "two", "sell"):
            A = c["arms"][arm]
            m = A[MAIN_BOUND]["lev"]["20"]
            L.append("%-7s %-9s %7s (%7s) %8.0f %8.0f %7.0f %8.0f  %-10s %6d %6d | %8s %8.0f %7.0f  %-10s %6d | %s" % (
                l, ARM_NAME[arm], _f(m["yearly"]), _f(yr(c, arm, "5/wk")), m["income"], A["price_closed"], A[MAIN_BOUND]["swap"], m["floor"],
                m["floor_at"], A["trades"], A["orders"], _f(f["yearly"]), f["income"], f["floor"], f["floor_at"], f["trades"],
                word(m["yearly"], f["yearly"]) if arm != "sell" else "(reference)"))
    p = fx["_portfolio"]
    mfx = _med([fx[l]["yearly"] for l in LEGS])
    L.append("FX 7-leg portfolio (t508._joint_leg, one account): income %.0f floor %.0f yearly %s trades %d orders %d floor at %s; "
             "median single FX leg yearly %s" % (p["income"], p["floor"], _f(p["yearly"]), p["trades"], p["orders"], p["floor_at"], _f(mfx)))
    for arm in ("buy", "two"):
        ws = [word(yr(C[l], arm), fx[l]["yearly"]) for l in LEGS]
        me = _med([yr(C[l], arm) for l in LEGS])
        L.append("%-9s median yearly %s (5/wk %s; 1:10 %s, 1:50 %s); against its own FX leg won %d lost %d tie %d; vs the median FX leg %s: %s; "
                 "vs the FX portfolio %s: %s" % (
                     ARM_NAME[arm], _f(me), _f(_med([yr(C[l], arm, "5/wk") for l in LEGS])), _f(_med([yr(C[l], arm, MAIN_BOUND, 10) for l in LEGS])),
                     _f(_med([yr(C[l], arm, MAIN_BOUND, 50) for l in LEGS])), ws.count("won"), ws.count("lost"), ws.count("tie"), _f(mfx),
                     word(me, mfx), _f(p["yearly"]), word(me, p["yearly"])))
    L.append("")
    L.append("4. THE END MARKS (%s): what is still open on the last hour and enters the liquidation income at its floating" % wb)
    L.append("   index (buy side | sell side): open since, FX lots of the open basket (x M index lots), price floating, accrued swap 7/wk; "
             "the arm's end mark = the last hour's floating with the accrued swap, closed = the closed baskets with their swap")
    for l in LEGS:
        e = C[l]["end"]
        parts = []
        for s in ("long", "short"):
            x = e[s]
            parts.append(("open since %s, %.2f lots, floating %.0f, swap %.0f" % (x["since"], x["lots_fx"], x["fl_price"], x["swap_accrued"]))
                         if x["open"] else "flat")
        mb_ = C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]
        mt_ = C[l]["arms"]["two"][MAIN_BOUND]["lev"]["20"]
        L.append("   %-7s %s | %s ; buy-only closed %.0f + end mark %.0f = %.0f; two-sided closed %.0f + end mark %.0f = %.0f" % (
            l, parts[0], parts[1], mb_["closed"], mb_["terminal"], mb_["income"], mt_["closed"], mt_["terminal"], mt_["income"]))
    L.append("   FX documents (uncut): the open baskets at the end (side, knees, open date, document floating) and the leg's end mark")
    for l in LEGS:
        f = fx[l]
        ob = ", ".join("%s %d knees since %s (%.0f)" % (o["side"], o["levels"], o["since"], o["profit"]) for o in f.get("open_end") or []) or "none"
        L.append("   %-7s closed %.0f + end mark %.0f = %.0f; open: %s; carried in %s" % (l, f["closed"], f["terminal"], f["income"], ob, f.get("carried")))
    L.append("   FX portfolio: closed %.0f + end mark %.0f = %.0f" % (p["closed"], p["terminal"], p["income"]))
    L.append("")
    pcts = ("-8.6",) + tuple("%.1f" % x for x in SENS_LONG)
    L.append("5. THE SWAP: the two conventions (reader correction 5) and the historical long rate (correction 2) - yearly at 1:20, 7/wk; "
             "acc = the swap accrued into the floating (MT5 equity), doc = the FX documents' convention (booked at the close only, the end "
             "mark without the open basket's swap); short kept at -1.8")
    L.append("config  arm       " + " ".join("%-16s" % ("long %s acc / doc" % p_) for p_ in pcts) + " | trades")
    for l in LEGS:
        for arm in ("buy", "two"):
            L.append("%-7s %-9s " % (l, ARM_NAME[arm]) + " ".join(
                "%-16s" % ("%s / %s" % (_f(_yr_sens(C[l], arm, p_)), _f(_yr_sens(C[l], arm, p_, False)))) for p_ in pcts)
                + " | %d" % C[l]["arms"][arm]["trades"])
    for arm in ("buy", "two"):
        L.append("median  %-9s " % ARM_NAME[arm] + " ".join(
            "%-16s" % ("%s / %s" % (_f(_med([_yr_sens(C[l], arm, p_) for l in LEGS])), _f(_med([_yr_sens(C[l], arm, p_, False) for l in LEGS]))))
            for p_ in pcts))
    L.append("   which half moves with the rate (buy-only acc, median over configs): income %s, floor %s (long -8.6 / -6.0 / -4.3 / 0)" % (
        " / ".join("%.0f" % (_med([_row_sens(C[l], "buy", p_)["income"] for l in LEGS]) or 0) for p_ in pcts),
        " / ".join("%.0f" % (_med([_row_sens(C[l], "buy", p_)["floor"] for l in LEGS]) or 0) for p_ in pcts)))
    L.append("   5/wk at -8.6: buy-only median %s acc / %s doc" % (
        _f(_med([yr(C[l], "buy", "5/wk") for l in LEGS])), _f(_med([C[l]["arms"]["buy"]["5/wk"]["noaccrual_20"]["yearly"] for l in LEGS]))))
    L.append("")
    L.append("6. THE LEVERAGE SWEEP (yearly per config, swap 7/wk accrued; floor halves and floor dates 1:10 / 1:20 / 1:50)")
    L.append("config  arm        1:10     1:20     1:50   | floor 1:10 / 1:20 / 1:50 | floor at 1:10 / 1:20 / 1:50")
    for l in LEGS:
        for arm in ("buy", "two"):
            A = C[l]["arms"][arm][MAIN_BOUND]["lev"]
            L.append("%-7s %-9s %7s  %7s  %7s   | %.0f / %.0f / %.0f | %s / %s / %s" % (
                l, ARM_NAME[arm], _f(A["10"]["yearly"]), _f(A["20"]["yearly"]), _f(A["50"]["yearly"]), A["10"]["floor"], A["20"]["floor"],
                A["50"]["floor"], A["10"]["floor_at"], A["20"]["floor_at"], A["50"]["floor_at"]))
    L.append("")
    L.append("7. THE GATES ON THE INDEX per config (buy side): ADX trending share of the H1 rows, ADX-blocked share of the flat hours, rows "
             "rejected (step / take), vol-candle blocks (first orders / adds), gap events, market-closed refusals (open / add / take), knees")
    for l in LEGS:
        k_, a_ = C[l]["ctr"]["long"], C[l]["adx"]["long"]
        L.append("   %-7s trend %.1f pct, flat-blocked %.1f pct, rej %d/%d, vol %d/%d, gaps %d, closed %d/%d/%d, max knees %d, baskets with >= 10 "
                 "knees %d" % (l, 100.0 * (a_["trend_share_rows"] or 0), 100.0 * (a_["flat_blocked_share"] or 0), k_["rej_step"], k_["rej_take"],
                               k_["vol_block_open"], k_["vol_block_add"], k_["gap_events"], k_["closed_open"], k_["closed_add"], k_["closed_tp"],
                               C[l]["arms"]["buy"]["kmax"], C[l]["arms"]["buy"]["deep"]))
    L.append("")
    if old:
        O = old["cells"]
        yo = (_ns(B_DAY) - _ns(A_DAY)) / 1e9 / YEAR
        L.append("8. W3 DECOMPOSED: buy-only at 1:20, 7/wk, the old window %s..%s (logs/t654/study.json) against %s..%s - which half moved "
                 "(income per year, floor), trades, floor date; the own FX leg on both windows" % (A_DAY, B_DAY, wa, wb))
        L.append("config   yearly old -> mid   income/yr old -> mid   floor old -> mid      trades old -> mid  floor at old / mid       "
                 "| FX leg old -> mid")
        for l in LEGS:
            mo, mm = O[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"], C[l]["arms"]["buy"][MAIN_BOUND]["lev"]["20"]
            L.append("%-7s  %6s -> %6s    %7.0f -> %7.0f     %7.0f -> %7.0f   %5d -> %5d     %s / %s  | %s -> %s" % (
                l, _f(mo["yearly"]), _f(mm["yearly"]), mo["income"] / yo, mm["income"] / yrs, mo["floor"], mm["floor"], O[l]["arms"]["buy"]["trades"],
                C[l]["arms"]["buy"]["trades"], mo["floor_at"], mm["floor_at"], _f(old["fx"][l]["yearly"]), _f(fx[l]["yearly"])))
        L.append("   medians: index buy %s -> %s; FX single leg %s -> %s; FX portfolio %s -> %s" % (
            _f(_med([yr(O[l], "buy") for l in LEGS])), _f(_med([yr(C[l], "buy") for l in LEGS])), _f(_med([old["fx"][l]["yearly"] for l in LEGS])),
            _f(mfx), _f(old["fx"]["_portfolio"]["yearly"]), _f(p["yearly"])))
        L.append("")
    L.append("9. VERDICT TABLES (scripts/verdict_table.py), one per config, control = its own real FX leg (uncut document)")
    L.append("")
    L += verdict_tables(R)
    L.append("10. THE WORD ACROSS CONFIGS (scripts/leg_or_law.py, material %.2f of yearly; effect per config = yearly at 1:20, 7/wk). The 7 "
             "configs share ONE US500 path, so the sign test's independence is generous (ГРАНИЦА КОРПУСА)" % MATERIAL)
    nan = float("nan")
    rows = [LL.judge({l: (yr(C[l], "buy") or nan) - (fx[l]["yearly"] or nan) for l in LEGS}, material=MATERIAL, name="B idx vs own FX leg"),
            LL.judge({l: (_yr_sens(C[l], "buy", "-8.6", False) or nan) - (fx[l]["yearly"] or nan) for l in LEGS}, material=MATERIAL,
                     name="B idx doc-conv vs own FX"),
            LL.judge({l: (yr(C[l], "two") or nan) - (fx[l]["yearly"] or nan) for l in LEGS}, material=MATERIAL, name="2 idx vs own FX leg"),
            LL.judge({l: (yr(C[l], "two") or nan) - (yr(C[l], "buy") or nan) for l in LEGS}, material=MATERIAL, name="2 idx vs B idx")]
    if old:
        rows.append(LL.judge({l: (yr(C[l], "buy") or nan) - (yr(old["cells"][l], "buy") or nan) for l in LEGS}, material=MATERIAL,
                             name="B idx mid vs to 2020-07"))
    L.append(LL.render(rows))
    L.append("")
    L.append("11. PREDICTIONS (written 03.11.2026 21:38 before any number, docs/tasks.yaml T-654 predict_mid_1103)")
    for (pid, p_, txt), (_pid, hit, why) in zip(PRED_MID, score_mid(R, old)):
        L.append("  %s p=%.2f %s -> %s: %s" % (pid, p_, txt, "HIT" if hit else "MISSED", why))
    L.append("")
    L.append("12. CAVEATS")
    L.append("  * " + DEBT + ". Every number above carries it.")
    L.append("  * DEBT T-638 (historical swap): today's mode-5 rates applied to 2015-2022; the bound is printed in section 5 (the long rate "
             "-6.0 / -4.3 / 0), the short kept at -1.8 in all rows.")
    L.append("  * DEBT T-654 (the independent reader of this extension): not done; nothing goes to FINDINGS before it.")
    L.append("  * ГРАНИЦА КОРПУСА: one US500 path; the 7 configs share every date of it, so 7 configs are not 7 observations; a config's "
             "yearly moves with the feed's micro-structure (the reader measured -0.009..+0.066 under whole-tape thinning on 2015-2020), "
             "the crash floor does not (a saturated ladder); Dukascopy's prices, spreads and sessions are not Robo's.")
    L.append("  * ГРАНИЦА КОРПУСА: the FX comparator documents carry their own spread and swap book (the T-629 mid controls); neither side "
             "has restart slippage; both windows end on %s with open baskets marked at their floating (section 4), so the end mark is "
             "one hour's price on both sides." % wb)
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # re-quantization to the Robo tick
    q = requant(np.array([2071.484, 2071.455, 2071.449, 2071.551]))
    check(np.allclose(q, [2071.5, 2071.5, 2071.4, 2071.6]) and np.allclose(np.round(q * 10), q * 10), "re-quantize: 0.001 tape to the 0.1 tick (%s)" % q)
    # H1 bars from ticks
    t0 = _ns("2015-03-04")
    tn = t0 + np.array([0, 60, 1800, 3599, 3600, 7300], dtype=np.int64) * 10 ** 9
    bid = np.array([10.0, 12.0, 9.0, 11.0, 20.0, 21.0])
    b = h1_bars(tn, bid)
    check(b["open"].tolist() == [10.0, 20.0, 21.0] and b["high"].tolist() == [12.0, 20.0, 21.0] and b["low"].tolist() == [9.0, 20.0, 21.0]
          and b["close"].tolist() == [11.0, 20.0, 21.0] and b["time"].iloc[1] - b["time"].iloc[0] == 3600, "H1 bars: open/high/low/close per server hour")
    # closed periods
    tn2 = _ns("2015-03-04") + np.array([0, 600, 600 + 10 * 3600, 600 + 10 * 3600 + 60], dtype=np.int64) * 10 ** 9   # Wednesday, a 10-h gap
    tnw = _ns("2015-03-06") + np.array([20 * 3600, 20 * 3600 + 2 * 86400 + 3 * 3600], dtype=np.int64) * 10 ** 9    # Friday 20:00 -> Sunday 23:00
    check(closed_periods(tn2)["inside"] == 1 and closed_periods(tnw)["weekend"] == 1 and closed_periods(tnw)["inside"] == 0,
          "closed periods: a 10-h night gap counts inside the week, the weekend gap does not")
    # nights and weights
    R, W = nights(_ns("2015-03-02"), _ns("2015-03-09"))           # Monday .. next Monday
    wd = ((R // 10 ** 9 // 86400) + 3) % 7
    check(R.size == 4 and wd.tolist() == [1, 2, 3, 4] and W["7/wk"].tolist() == [1, 1, 3, 1] and W["5/wk"].sum() == 4,
          "rollovers: Tue..Fri 00:00 inside (Mon 00:00 is the window start), Thursday x3 at 7/wk (%s)" % wd.tolist())
    # the lot rule
    check(abs(lot_scale(10.0, 0.17) - 10.0 / 0.17) < 1e-12 and abs(0.01 * lot_scale(10.0, 0.17) * 1.0 * 0.17 - 0.01 * 10.0) < 1e-12,
          "lots: one FX lot-step moves the same USD per transplanted pip as the FX first knee per pip")
    # the transplant + swap on a synthetic tape through the REAL machine
    cfg = {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 0, "grid_level_base_buy": 6, "grid_level2_start_base_buy": 0,
           "grid_level2_add_pips_base_buy": 0, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0, "grid_stop_base_buy": 0,
           "take_proffit_base_pips_buy": 10, "take_proffit_level1_base_buy": 0, "take_proffit_level1_corr_base_buy": 0,
           "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 0, "take_proffit_level3_base_buy": 0,
           "take_proffit_level3_fix_pips_base_buy": 0, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0,
           "multi_lots_level2_start_base_buy": 0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level3_base_buy": 0,
           "multi_lots_level3_corr_base_buy": 0.0, "mult4_base_buy": 0, "mult4_add_base_buy": 0.0, "mult_stop_base_buy": 0,
           "max_lot_base_buy": 3.0, "max_open_orders_base_buy": 15, "lots_base_buy": 0.01}
    cfg.update({k.replace("_buy", "_sell"): v for k, v in list(cfg.items())})
    k, M = 0.2, 50.0                                  # one card pip = 0.2 index points; 1 FX lot = 50 index lots
    a = _ns("2015-03-02")                              # Monday 00:00
    # 4 days, 1 tick per 10 minutes inside 09:00-23:00: down 2.1 points (over 10 pips x k = 2.0) on Tuesday, up to 2002.1 on Thursday
    ts, px = [], []
    for d in range(4):
        for m in range(9 * 60, 23 * 60, 10):
            t = a + (d * 1440 + m) * 60 * 10 ** 9
            p = 2000.0
            if d >= 1 and m >= 12 * 60:
                p = 1997.9
            if d == 3 and m >= 15 * 60:
                p = 2002.1
            ts.append(t)
            px.append(p)
    tape = {"tn": np.array(ts, dtype=np.int64), "bid": requant(np.array(px)), "ask": requant(np.array(px) + 0.3)}
    b_ns = a + 4 * 86400 * 10 ** 9
    tp0 = machine_tape(tape, a, b_ns, k, M)
    check(abs(tp0["point"] - 0.02) < 1e-15 and tp0["digits"] == 1, "transplant: machine point = k / 10 (one card pip = k index points), digits 1")
    empty = T.build_rows(None, None, cfg, "long", False, False)
    geo = {s: T.side_geo(tp0, cfg, s, empty) for s in ("long",)}
    nf = dict(adaptive=0, adx=0, vol=0, closed=1, ladder=1, shared=False, fallback=False)
    r0 = T.pair_run(tp0, geo, {"long": empty}, nf)["long"]
    check(r0["levels"].tolist() == [2] and r0["ctr"]["adds"] == 1, "transplant: a 2.1-point drop (over 10 card pips x k 0.2) adds knee 2, one basket closed (%s)" % r0["levels"].tolist())
    sw = swap_post(tp0, r0, "long", "7/wk")
    tp1 = machine_tape(tape, a, b_ns, k, M, swap_bound="7/wk")
    geo1 = {"long": T.side_geo(tp1, cfg, "long", empty)}
    r1 = T.pair_run(tp1, geo1, {"long": empty}, nf)["long"]
    same = np.array_equal(r0["close"], r1["close"]) and np.array_equal(r0["levels"], r1["levels"])
    d = (r1["profit"] - r0["profit"]) - sw["basket"]
    # by hand: knee 1 (0.01 FX lot) open Monday 09:00 at ask 2000.3, knee 2 (0.02) Tuesday 12:00 at 1998.2; nights Tue 00:00 (0.01 lot,
    # price bid 2000.0), Wed 00:00 (0.03, 1997.9), Thu 00:00 x3 (0.03, 1997.9); close Thursday 15:00
    hand = -8.6 / 100 / 360 * M * (0.01 * 2000.0 + 0.03 * 1997.9 + 3 * 0.03 * 1997.9)
    check(same and abs(d).max() <= 0.011 * 2 and abs(sw["basket"][0] - round(hand, 2)) <= 0.011,
          "swap mode 5: the post-hoc swap equals the machine's own (diff %.3f) and the hand count %.2f (post %.2f)" % (abs(d).max(), hand, sw["basket"][0]))
    e = _hour_last(tp0)
    hw = int(np.searchsorted(tp0["tn"][e], a + (2 * 1440 + 10 * 60) * 60 * 10 ** 9))      # Wednesday 10:00
    exp_acc = -8.6 / 100 / 360 * M * (0.01 * 2000.0 + 0.03 * 1997.9)
    check(abs(sw["accrued"][hw] - exp_acc) < 1e-6 and sw["accrued"][-1] == 0.0 and r0["ctr"]["opens"] == 2,
          "swap accrual: the floating on Wednesday carries the two nights so far (%.4f vs %.4f); the basket reopened Thursday has none" % (
              sw["accrued"][hw], exp_acc))
    # the window option's swap sensitivity: the long rate replaced is linear (-4.3 = half of -8.6), 0 charges nothing
    swh, sw0 = swap_post(tp0, r0, "long", "7/wk", pct=-4.3), swap_post(tp0, r0, "long", "7/wk", pct=0.0)
    check(abs(swh["total"] - 0.5 * sw["total"]) < 1e-9 and sw0["total"] == 0.0 and abs(swh["accrued"][hw] - 0.5 * exp_acc) < 1e-6
          and win_cache() == CACHE and win_cache(*MID) != CACHE,
          "window option: the long-rate sensitivity is linear (-4.3 -> %.4f of %.4f, 0 -> %.1f); the default window keeps logs/t654" % (
              swh["total"], sw["total"], sw0["total"]))
    # money and the floor date through the real machine
    ser = {"long": side_series(tp0, r0, "long", "7/wk")}
    leg = arm_leg(tp0, ser, "buy", 20)
    mr = money_row(leg, 4 / 365.25)
    check(mr["trades"] == 1 and mr["floor"] > 0 and mr["floor_at"] is not None and abs(mr["closed"] - float(r0["profit"][0] + sw["basket"][0])) < 1e-6,
          "money: one trade, a positive piggy floor dated by the machine (%s), closed income = price + swap" % mr["floor_at"])
    lg10 = arm_leg(tp0, ser, "buy", 10)
    check(max(h[2] for h in lg10["hours"]) == 2 * max(h[2] for h in leg["hours"]), "margin: 1:10 doubles the 1:20 margin")
    # scoring words
    check(word(0.10, 0.05) == "won" and word(0.05, 0.10) == "lost" and word(0.1005, 0.10) == "tie" and in_crash("2020-03-23") and not in_crash("2020-04-01"),
          "words: won / lost / tie band 2 percent; the crash window is half-open")
    print("self-test: %d failure(s)" % len(fails))
    return 1 if fails else 0


def judge_mini_window(c: dict, path: str) -> str:
    """Did the window option's changed paths fire in the mini-run: the long-rate sensitivity (linear, 0 charges nothing), the
    doc-convention rows, the end block of the open baskets."""
    L = ["  judged (%s): the changed paths of the window option" % path]
    sw = c["swap"][MAIN_BOUND]["long"]["total"]
    for p_ in ("%.1f" % x for x in SENS_LONG):
        s_ = c["sens"][p_]["buy"]["swap"]
        L.append("    long %s: buy-only swap %.2f = %.4f x the -8.6 total %.2f (linear expects %.4f); yearly acc %s / doc %s, income %.0f floor %.0f" % (
            p_, s_, s_ / sw if sw else 0.0, sw, float(p_) / -8.6, _f(c["sens"][p_]["buy"]["acc"]["yearly"]), _f(c["sens"][p_]["buy"]["noacc"]["yearly"]),
            c["sens"][p_]["buy"]["acc"]["income"], c["sens"][p_]["buy"]["acc"]["floor"]))
    for arm in ("buy", "two"):
        A = c["arms"][arm][MAIN_BOUND]
        m, n = A["lev"][str(MAIN_LEV)], A["noaccrual_%d" % MAIN_LEV]
        L.append("    %s -8.6: acc yearly %s (income %.0f, floor %.0f, end mark %.0f) / doc yearly %s (income %.0f, floor %.0f, end mark %.0f)" % (
            ARM_NAME[arm], _f(m["yearly"]), m["income"], m["floor"], m["terminal"], _f(n["yearly"]), n["income"], n["floor"], n["terminal"]))
    for s in ("long", "short"):
        e = c["end"][s]
        L.append("    end block %s: open %s since %s, %.2f FX lots, price floating %.0f, accrued swap %.2f (the swap line 'open at the end' %.2f)" % (
            s, e["open"], e["since"], e["lots_fx"], e["fl_price"], e["swap_accrued"], c["swap"][MAIN_BOUND][s]["terminal"]))
    L.append("    prediction written before the mini (scratch, 21:50 by date): same path and all baskets within cents rounding - HIT; linear "
             "long-rate sensitivity and 0 at 0 - HIT; end block present - HIT; the doc convention at least the accrued yearly when the "
             "buy side is open at the end - read the -8.6 lines above: BOTH halves move (the doc convention drops the open basket's "
             "accrued swap from the end mark, so the income rises, and the floating without the swap lowers the floor), and on a "
             "NEGATIVE income a lower floor makes the ratio more negative, so the prediction holds only where the income is positive")
    return "\n".join(L)


def main_window(a) -> int:
    wa, wb = a.window
    _ns(wa), _ns(wb)
    cache = win_cache(wa, wb)
    syms = tuple(x.strip().upper() for x in a.syms.split(",")) if a.syms else LEGS
    if a.mini:
        mini(sym=syms[0] if a.syms else MINI[0], a_day=wa, b_day=wb, cache=cache, sens=True)
        return 0
    if a.run:
        study(a_day=wa, b_day=wb, syms=syms, h1=False, sens=True)
    if a.report or a.run:
        R = load_study(cache)
        if set(R["cells"]) != set(LEGS):
            print("[t654] %s holds %s, not the 7 configs - no report" % (cache, sorted(R["cells"])))
            return 0
        old = load_study(CACHE) if os.path.exists(os.path.join(CACHE, "study.json")) else None
        mt = ""
        # the judged mini-run of the window option: its own cache, or the newest mini of a window ending on the same day
        cand = [os.path.join(cache, "mini.json")] + sorted(glob.glob(os.path.join(CACHE, "win_*_%s" % wb, "mini.json")), key=os.path.getmtime, reverse=True)
        mp = next((x for x in cand if os.path.exists(x)), None)
        if mp:
            with io.open(mp, encoding="utf-8") as f:
                mc = json.load(f)
            mt = render_mini(mc) + "\n" + judge_mini_window(mc, os.path.relpath(mp, ROOT).replace(os.sep, "/"))
        txt = render_window(R, now=a.now, mini_txt=mt, old=old)
        if a.write:
            with io.open(os.path.join(ROOT, a.write) if not os.path.isabs(a.write) else a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            print("[t654] written %s" % a.write)
        else:
            sys.stdout.write(txt)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--h1-path", action="store_true", help="add the replica-on-H1-path arm to logs/t654/study.json")
    ap.add_argument("--write", default=None)
    ap.add_argument("--now", default="")
    ap.add_argument("--window", nargs=2, metavar=("FROM", "TO"), default=None,
                    help="another judged window (server days), e.g. the whole mid era 2015-01-20 2022-05-01; its own cache "
                         "logs/t654/win_FROM_TO, the swap sensitivity and the tape audit on, the T-638 H1 toy off; the default window "
                         "keeps the T-654 behaviour")
    ap.add_argument("--syms", default=None, help="comma list of configs for --run / --mini with --window (default all 7; --mini: the first)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.window and tuple(a.window) != (A_DAY, B_DAY):
        return main_window(a)
    if a.mini:
        mini()
        return 0
    if a.run:
        study()
    if a.h1_path:
        R0 = load_study()
        R0["h1_path"] = h1_path_study()
        with io.open(os.path.join(CACHE, "study.json"), "w", encoding="utf-8") as f:
            json.dump(R0, f, ensure_ascii=False, indent=1, default=str)
    if a.report or a.run:
        R = load_study()
        sp = os.path.join(CACHE, "sessions.json")
        if not os.path.exists(sp):
            with io.open(sp, "w", encoding="utf-8") as f:
                json.dump(session_profile(_ns(A_DAY), _ns(B_DAY)), f, indent=1)
        with io.open(sp, encoding="utf-8") as f:
            R["sessions"] = json.load(f)
        mt = ""
        mp = os.path.join(CACHE, "mini.json")
        if os.path.exists(mp):
            with io.open(mp, encoding="utf-8") as f:
                mt = render_mini(json.load(f))
        txt = render(R, now=a.now, mini_txt=mt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write) if not os.path.isabs(a.write) else a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            print("[t654] written %s" % a.write)
        else:
            sys.stdout.write(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
