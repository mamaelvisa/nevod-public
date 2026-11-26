# -*- coding: utf-8 -*-
"""T-664 stage 3: EVERY ROBO NON-FX CFD WITH A TICK TAPE ON THE T-653 REPLICA - the 7 transferred configs, buy-only and both sides, under
the Robo terms (c), fair financing (b) and futures-like financing (a, indices only), on 2015-01-20..2022-05-01 and 2022-06-01..2026-07-15,
paired per config and per instrument, against the mid-era FX legs only.

The operator's word in the chat, 04.11.2026 22:53 (time by date), verbatim 'давай уже проверим всё'.

THE MACHINES (imported, never edited): scripts/t653_toy_fidelity.py (the engine replica, = the engine to the cent on the 7 live FX legs,
FINDINGS T-653.1); scripts/t654_index_replica.py (run_config: both sides in one pair_run with the history flags, side_series / swap_post:
the financing booked per basket and accrued into the hourly floating, arm_leg: buy-only = the long side, two-sided = both on one account
with the larger side's margin, fx_usd_per_pip); scripts/t655_index_leg.py (money: t508._row_of = liquidation income and the piggy floor of
t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp, stop-out 50; joint); scripts/t657_fair_carry.py (the
FX cell with the engine swap (c) and the plain policy differential (b)); scripts/t638_index_toy.py (the transplant scale k);
scripts/t537_era_swap.py (the policy-rate step function, EUR = the ECB deposit facility rate).

WHAT THIS FILE GENERALISES FROM T-654 / T-657 (stated; everything else is theirs):
  SPEC     per instrument from docs/reports/T664_census.json (Robo ECN, read 2026-11-04): tick size and digits (the Dukascopy tape is
           RE-QUANTIZED to the Robo tick), contract, profit currency, swap mode / long / short / triple day, margin = order_calc_margin of
           1 lot / notional (indices 1 percent = 1:100, XAUUSD 0.2 percent = 1:500, XAGUSD 0.4 percent = 1:250).
  MONEY    in the PROFIT currency of the instrument (USD for the US indices and metals; EUR for DE40; JPY for JP225). The yearly ratio
           income / floor is a ratio of two sums in one currency, so it does not depend on the currency; a time-varying conversion to USD
           would move it slightly - DEBT T-664 (the conversion tapes EURUSD / USDJPY 2015-2026 are not joined here).
  SCALE k  the T-638 / T-654 mid rule per market: sd of the day-to-day log change of the market's Dukascopy H1 mid on the early span
           (the market's own coverage, 2013..2014) x its price at 2015-01-20 / the leg's early-era daily vol in pips. Window 2: k x the
           price at 2022-06-01 / the price at 2015-01-20 (the T-657 reader's 'scaled' rule: the T-638 price factor at the new start).
  LOTS     M = USD per pip of one FX lot of the leg / (contract x k) index lots per FX lot (T-654), in the profit currency.
  NIGHTS   00:00 server rollovers ending a trading day Mon..Fri (00:00 Tue..Sat), the night of the broker's triple day x3 (Robo
           swap_rollover3days: 5 Friday -> 00:00 Sat x3 for indices / energies / crypto, 3 Wednesday -> 00:00 Thu x3 for metals): 7 a
           week. The machine runs with swap 0; the financing is booked after the run per basket and accrued into the hourly floating
           (the T-654 / T-657 convention; T-657's mini-run proved the path does not move).
  FINANCING (percent a year of the price at the night, 360-day year as MT5 mode 5; negative = paid):
    (c) ROBO   mode 5: the census long / short percent; mode 1 (metals): swap points x point / price(R) x 360 x 100 = the same money as
               points x point x contract per lot per night.
    (b) FAIR   long -r(ccy, R), short +r(ccy, R): the policy rate of the profit currency in force one second before R, no markup (for gold
               and silver the plain cost of money - the lease rate is taken as 0).
    (a) FUTURES-LIKE  indices only: long -(r - DY), short +(r - DY). DY = 1.8 for US500 (T-657); the other indices have NO dividend
               series and no stated constant here - (a) is not run for them (DEBT T-662: dividend yields by index).
  COMPARATOR  window 1 ONLY: the 7 mid FX legs on the replica (logs/t657/report.json win.mid.fx_leg, = the engine documents T-629 to 0.1
           percent) under (c) and (b). Window 2 has NO honest FX comparator in the corpus: the 'mid' configs of t653.sources are, key for
           key, the live champions of the 'ours' window (T215_ROBO manifests arms.control - checked 2026-11-04 on all 7 legs, 0 differing
           keys), so running them on 2022-06..2026-07 IS the in-sample 'ours' cell. Window 2 is judged only as (b) / (a) vs (c) on the
           instrument itself; the FX comparison there stays a DEBT (T-662: a config chosen before 2022-06 does not exist in the corpus).
  PAIRING  per config: (b) vs (c) and (a) vs (c) (the financing lever) and the instrument vs its OWN FX leg under the same financing
           (t640_own_take.word, tie band 0.02 x |control yearly|; dominance when an income is negative); per instrument the count over 7
           configs and the word of scripts/leg_or_law.py over the 7 config effects (material 0.10; the 7 configs share ONE path of the
           instrument, so the word is reference, not 7 independent legs).

    python -X utf8 scripts/t664_replica.py --self-test
    python -X utf8 scripts/t664_replica.py --mini                      # judged mini-run: US500 EURUSD + USDJPY configs, 2015-01-20..2016-01-20
    python -X utf8 scripts/t664_replica.py --run --inst US500,USTEC [--win w1,w2]
    python -X utf8 scripts/t664_replica.py --report --now "<date>" --write docs/reports/T664_replica.txt

table:ok - every run-result table goes through scripts/verdict_table.py (control = the Robo-terms (c) run of the same config); the compact
  summary rows carry yearly with both halves (income, floor) and trades, stated as a summary of those tables.
rank:ok - nothing is selected: all 7 configs of every instrument are reported with their median; the financing models are fixed above.
leg:ok - per instrument the 7 configs are paired with their own FX legs and the cross-config word comes from leg_or_law.judge (reference:
  one path per instrument); instruments are reported one by one, never pooled into a verdict.
money:ok - every floor is t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine (mode tp) via t655.money / t508._row_of; the
  financing accrual adds a cost / credit to the floating before the machine sees it, it is not a second money rule.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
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

import t653_toy_fidelity as T          # noqa: E402  the replica (imported, never edited)
import t654_index_replica as X         # noqa: E402
import t655_index_leg as L5            # noqa: E402

NS = 10 ** 9
DAY_NS = 86400 * NS
YEAR = 365.25 * 86400.0
LEGS = T.LIVE
CENSUS = os.path.join(ROOT, "docs", "reports", "T664_census.json")
CACHE = os.path.join(ROOT, "logs", "t664")
IDX_TICKS = "D:/Nevod_tick_cache_duka_idx"
T664_TICKS = "D:/Nevod_tick_cache_duka_t664"
WINDOWS = {"w1": ("2015-01-20", "2022-05-01"), "w2": ("2022-06-01", "2026-07-15")}
WARM_S = X.WARM_S
TIE = 0.02
MATERIAL = 0.10
FX_MED_W1 = 0.087                       # T-629 / T-654: the median single FX leg on mid (R2's reference)
#: instrument -> Robo symbol, Dukascopy feed, the bars market for k, tick cache, kind, dividend yield of (a) (None = (a) not run)
INSTR = {
    "US500": dict(robo=".US500Cash", feed="USA500IDXUSD", market="US500", ticks=IDX_TICKS, kind="index", dy=1.8),
    "USTEC": dict(robo=".USTECHCash", feed="USATECHIDXUSD", market="USTEC", ticks=IDX_TICKS, kind="index", dy=None),
    "US30": dict(robo=".US30Cash", feed="USA30IDXUSD", market="US30", ticks=IDX_TICKS, kind="index", dy=None),
    "DE40": dict(robo=".DE40Cash", feed="DEUIDXEUR", market="DE40", ticks=IDX_TICKS, kind="index", dy=None),
    "JP225": dict(robo=".JP225Cash", feed="JPNIDXJPY", market="JP225", ticks=IDX_TICKS, kind="index", dy=None),
    "XAUUSD": dict(robo="XAUUSD", feed="XAUUSD", market="XAUUSD", ticks=T664_TICKS, kind="metal", dy=None),
    "XAGUSD": dict(robo="XAGUSD", feed="XAGUSD", market=None, ticks=T664_TICKS, kind="metal", dy=None),   # market None: no H1 bars file, see scales()
}
ARMS = ("buy", "two")
SPREAD_CENSUS = {"XAUUSD": 0.06, "XAGUSD": 0.001}      # Robo ECN census spread_price 2026-11-04 (--spread -1 takes the instrument's own)
ARM_SIDES = {"buy": ("long",), "two": ("long", "short")}
MINI = ("US500", ("EURUSD", "USDJPY"), "2015-01-20", "2016-01-20")
T657_MINI = {"c": 1.0500243699062968, "b": 1.4623044433727113, "a": 1.5515436841306898}   # logs/t657/mini.json index money, EURUSD config
PRED = [("R1", 0.70, "on Robo's own terms the long financing of every index and commodity CFD is at least 5 percent a year above the policy "
                     "rate of its currency, and the short side receives less than the policy rate"),
        ("R2", 0.60, "on Robo terms no index or commodity grid (7 configs, median) beats the FX leg median 0.087 on 2015-01..2022-05; under "
                     "fair financing at least half of the indices do"),
        ("R3", 0.55, "energy and soft-commodity CFDs carry a roll cost that makes them worse than indices under any financing"),
        ("R4", 0.65, "gold and silver behave like FX legs (no markup advantage, swap both ways negative on Robo), not like indices")]
_RATES = None


def _ns(day: str) -> int:
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()) * NS


def _day(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d")


def _f(x, nd=3):
    return "-" if x is None or (isinstance(x, float) and x != x) else "%.*f" % (nd, x)


def _med(v):
    v = [x for x in v if x is not None and x == x]
    return float(np.median(v)) if v else None


def rates():
    global _RATES
    if _RATES is None:
        import t537_era_swap as E
        _RATES = E.load_rates()
    return _RATES


def rate_at(ccy: str, R_ns) -> np.ndarray:
    import t537_era_swap as E
    return E.rate_array(rates(), "EURDFR" if ccy == "EUR" else ccy, np.asarray(R_ns, dtype=np.int64) // NS - 1)


# ----------------------------------------------------------------------------- the spec from the census
def spec_of(inst: str, census_path: str = CENSUS) -> dict:
    with io.open(census_path, encoding="utf-8") as f:
        cen = json.load(f)
    rows = {r["name"]: r for r in cen["terminals"]["robo"]["symbols"]}
    r = rows[INSTR[inst]["robo"]]
    mr = float(r.get("margin_rate_of_notional") or 0.0)
    return {"robo": r["name"], "tick": float(r["trade_tick_size"]), "digits": int(r["digits"]), "point": float(r["point"]),
            "contract": float(r["trade_contract_size"]), "ccy": r["currency_profit"], "swap_mode": int(r["swap_mode"]),
            "swap_long": float(r["swap_long"]), "swap_short": float(r["swap_short"]), "triple": int(r["swap_rollover3days"]),
            "lev": round(1.0 / mr) if mr > 0 else None, "margin_rate": mr, "markup_long": r.get("markup_long"), "markup_short": r.get("markup_short"),
            "spread_price": r.get("spread_price"), "trade_mode": r.get("trade_mode"), "read_at": cen["read_at"]}


# ----------------------------------------------------------------------------- the tape
def tick_files(feed: str, d: str, a_ns: int, b_ns: int) -> list:
    out = []
    for p in sorted(glob.glob(os.path.join(d, "%s_*.parquet" % feed))):
        m = re.search(r"_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", os.path.basename(p))
        if not m:
            continue
        s, e = _ns(m.group(1)), _ns(m.group(2))
        if e <= a_ns or s >= b_ns:
            continue
        if not os.path.exists(p + ".quality.json"):
            raise SystemExit("[t664] %s has no .quality.json - an unfinished month, refused" % p)
        out.append(p)
    return out


def coverage_ok(feed: str, d: str, a_ns: int, b_ns: int) -> tuple:
    """(complete?, missing months): every calendar month touching [a, b) has a finished file."""
    have = set()
    for p in tick_files(feed, d, a_ns, b_ns):
        m = re.search(r"_(\d{4})-(\d{2})-01_", os.path.basename(p))
        if m:
            have.add((int(m.group(1)), int(m.group(2))))
    a, b = dt.datetime.utcfromtimestamp(a_ns // NS), dt.datetime.utcfromtimestamp((b_ns - 1) // NS)
    need, y, mo = [], a.year, a.month
    while (y, mo) <= (b.year, b.month):
        need.append((y, mo))
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    miss = [x for x in need if x not in have]
    return not miss, miss


def read_ticks_ns(path: str, a_ns: int, b_ns: int) -> tuple:
    """t653.read_ticks with the time column CAST TO NANOSECONDS first. Found 2026-11-04 on the USTEC cache: 100 of its 132 month files
    store time as timestamp[us] (the rest and all US500 files as [ns]); t653.read_ticks casts the column straight to int64, so a [us]
    file yields microseconds - its ticks land in 1970, before the window, and silently vanish (the first USTEC run kept 61 M of 327 M
    ticks). The machine itself is untouched; only the reading of the tape is done here."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    tb = pq.read_table(path, columns=["time", "bid", "ask"],
                       filters=[("time", ">=", pa.scalar(a_ns, type=pa.timestamp("ns"))), ("time", "<", pa.scalar(b_ns, type=pa.timestamp("ns")))])
    tn = tb.column("time").cast(pa.timestamp("ns")).cast(pa.int64()).to_numpy()
    bid = tb.column("bid").to_numpy().astype(np.float64)
    ask = tb.column("ask").to_numpy().astype(np.float64)
    if tn.size and np.any(np.diff(tn) < 0):
        o = np.argsort(tn, kind="stable")
        tn, bid, ask = tn[o], bid[o], ask[o]
    return tn, bid, ask


def read_tape(inst: str, sp: dict, a_ns: int, b_ns: int, log=print) -> dict:
    I = INSTR[inst]
    files = tick_files(I["feed"], I["ticks"], a_ns, b_ns)
    parts = [read_ticks_ns(p, a_ns, b_ns) for p in files]
    tn = np.concatenate([p[0] for p in parts])
    bid = np.concatenate([p[1] for p in parts])
    ask = np.concatenate([p[2] for p in parts])
    del parts
    if tn.size and np.any(np.diff(tn) < 0):
        o = np.argsort(tn, kind="stable")
        tn, bid, ask = tn[o], bid[o], ask[o]
    if tn.size and (int(tn[0]) < a_ns or int(tn[-1]) >= b_ns):
        raise SystemExit("[t664] %s: a tick outside the asked span (%s..%s) - a time unit is wrong, refused" % (inst, int(tn[0]), int(tn[-1])))
    raw_spread = float(np.median(ask - bid)) if tn.size else None
    nd = int(round(-math.log10(sp["tick"])))
    bid, ask = np.round(bid, nd), np.round(ask, nd)
    log("[t664] %s tape %s..%s: %d files, %d ticks, median raw spread %.4f, re-quantized to %g" % (
        inst, _day(a_ns // NS), _day(b_ns // NS), len(files), tn.size, raw_spread or 0.0, sp["tick"]))
    return {"tn": tn, "bid": bid, "ask": ask, "files": len(files), "raw_spread": raw_spread}


def machine_tape(tape: dict, sp: dict, a_ns: int, b_ns: int, k: float, M: float) -> dict:
    """t654.machine_tape with the instrument's digits and contract (swap 0 in the machine; the financing is booked after the run)."""
    tn, bid, ask = tape["tn"], tape["bid"], tape["ask"]
    i0, i1 = np.searchsorted(tn, a_ns), np.searchsorted(tn, b_ns)
    tn, bid, ask = tn[i0:i1], bid[i0:i1], ask[i0:i1]
    point = k / 10.0
    hours = tn // (3600 * NS)
    uh, hid = np.unique(hours, return_inverse=True)
    R, W = X.nights(a_ns, b_ns)
    j = np.searchsorted(tn, R, side="left") - 1
    jj = np.clip(j, 0, tn.size - 1)
    C = M * sp["contract"]
    conv = {"long": {"C": C, "rate": bid[jj] * C}, "short": {"C": C, "rate": ask[jj] * C}}
    spec = {"point": point, "digits": sp["digits"], "profit": sp["ccy"], "src": "T664 census %s" % sp["robo"], "swap_long": 0.0,
            "swap_short": 0.0, "C_static": C}
    return {"tn": tn, "bid": bid, "ask": ask, "rng": T._m1_range(tn, bid, point), "spr": np.rint((ask - bid) / point).astype(np.int64),
            "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid.astype(np.int64), "H": int(uh.size),
            "hour_s": (uh * 3600).astype(np.int64), "N": int(tn.size), "point": point, "digits": sp["digits"], "t_end": b_ns,
            "spec": spec, "R": R, "w": W["7/wk"], "W": W, "conv": conv, "j_R": j, "k": k, "M": M}


# ----------------------------------------------------------------------------- financing
def nights(a_ns: int, b_ns: int, triple: int) -> tuple:
    """00:00 rollovers ending a trading day Mon..Fri (00:00 Tue..Sat) strictly inside (a, b); the night ending the triple day x3.
    MT5 rollover3days counts Sunday = 0: 3 Wednesday -> the rollover at 00:00 Thursday, 5 Friday -> 00:00 Saturday."""
    days = np.arange(a_ns // DAY_NS, b_ns // DAY_NS + 2)
    wd = (days + 3) % 7                                   # 0 = Monday (epoch day 0 was a Thursday)
    sel = (wd >= 1) & (wd <= 5)                           # 00:00 Tue..Sat end the days Mon..Fri
    R = days[sel] * DAY_NS
    ended = wd[sel] - 1                                   # 0 = Monday .. 4 = Friday, the day the rollover ends
    trip = triple - 1                                     # MT5 weekday (Sunday 0) -> 0 = Monday
    w = np.where(ended == trip, 3.0, 1.0)
    keep = (R > a_ns) & (R < b_ns)
    return R[keep].astype(np.int64), w[keep]


def fin_pct(sp: dict, model: str, side: str, R_ns, px, dy=None) -> np.ndarray:
    """Percent a year of the price per night (360-day year); negative = paid by the position."""
    R_ns = np.asarray(R_ns, dtype=np.int64)
    if model == "zero":
        return np.zeros(R_ns.size)
    if model == "c":
        v = sp["swap_long"] if side == "long" else sp["swap_short"]
        if sp["swap_mode"] == 5:
            return np.full(R_ns.size, v)
        if sp["swap_mode"] == 1:
            return v * sp["point"] / np.asarray(px, dtype=np.float64) * 360.0 * 100.0
        raise ValueError("swap mode %s not modelled" % sp["swap_mode"])
    r = rate_at(sp["ccy"], R_ns)
    if model == "b":
        return -r if side == "long" else r
    if model == "p":
        # PERCENT-HELD (c'): today's census markup over the policy rate in force, held in PERCENT (not in points): long -(r + markup_long),
        # short +(r - markup_short). markup_short = r_now - short_pct_now, so the short receives less than r by the same margin.
        return -(r + sp["markup_long"]) if side == "long" else (r - sp["markup_short"])
    if model == "a":
        if dy is None:
            raise ValueError("(a) needs a dividend yield")
        return -(r - dy) if side == "long" else (r - dy)
    raise ValueError(model)


def overlay(tp: dict, sp: dict, a_ns: int, b_ns: int, side: str, model: str, dy=None) -> dict:
    """The machine tape with the night set, the weights x per-night percent and price(R) x C replaced, so that
    t654.swap_post(tp2, run, side, 'fin', pct=1.0) books pct(R) / 100 / 360 x w(R) x lots(R) x price(R) x M x contract."""
    R, w = nights(a_ns, b_ns, sp["triple"])
    tn = tp["tn"]
    j = np.searchsorted(tn, R, side="left") - 1
    jj = np.clip(j, 0, tn.size - 1)
    px = tp["bid"][jj] if side == "long" else tp["ask"][jj]
    C = tp["conv"][side]["C"]
    conv = dict(tp["conv"])
    conv[side] = {"C": C, "rate": px * C}
    return dict(tp, R=R, j_R=j, W={"fin": w * fin_pct(sp, model, side, R, px, dy)}, conv=conv)


# ----------------------------------------------------------------------------- the transplant
def scales(inst: str, log=print) -> dict:
    import t638_index_toy as I
    m = INSTR[inst]["market"]
    if m is None:
        return scales_from_ticks(inst, log=log)
    bars = I.load_bars(m)
    cov = I.coverage(bars)
    geos = I.geometries(LEGS)
    sc = I.scale_of(bars, cov, {l: geos[l] for l in LEGS}, "mid")
    log("[t664] %s scale: early sd_log %.5f, price at the judged start %.3f; k %s" % (
        inst, sc["sd_log"], sc["p0"], " ".join("%s %.4f" % (l, sc["k"][l]) for l in LEGS)))
    return {"k": sc["k"], "sd_log": sc["sd_log"], "p0": sc["p0"], "_bars": None}


def scales_from_ticks(inst: str, log=print) -> dict:
    """The T-638 mid rule for an instrument WITHOUT a 2013-2014 bars file (XAGUSD): sd of the day-to-day log change of the daily mid close
    on the FIRST judged year 2015-01-01..2016-01-01 of the tick tape itself (not the 2013-2014 selection span - those bars were never
    downloaded), x the mid at 2015-01-20 / the leg's early-era daily vol. The scale only SIZES the lots (M = USD per pip / (contract x k));
    nothing is selected on it. DEBT T-664: fetch XAGUSD H1 bars 2013-2014 and re-run the silver cells (the k would move a little)."""
    import t638_index_toy as I
    I_ = INSTR[inst]
    a_ns, b_ns = _ns("2015-01-01"), _ns("2016-01-01")
    parts = [read_ticks_ns(p, a_ns, b_ns) for p in tick_files(I_["feed"], I_["ticks"], a_ns, b_ns)]
    tn = np.concatenate([p[0] for p in parts])
    mid = 0.5 * (np.concatenate([p[1] for p in parts]) + np.concatenate([p[2] for p in parts]))
    del parts
    day = tn // DAY_NS
    last = np.flatnonzero(np.r_[day[1:] != day[:-1], True])
    bars = {"time": (tn[last] // NS).astype(np.int64), "close": mid[last], "spread": np.zeros(last.size)}
    sd = I.daily_logvol(bars, int(a_ns // NS), int(b_ns // NS))
    i0 = int(np.searchsorted(tn, _ns("2015-01-20")))
    p0 = float(mid[i0])
    geos = I.geometries(LEGS)
    k = {l: sd * p0 / float(geos[l]["dvol"]["early"]) for l in LEGS}
    log("[t664] %s scale FROM THE 2015 TICKS (no 2013-14 bars): sd_log %.5f, mid at 2015-01-20 %.4f; k %s" % (
        inst, sd, p0, " ".join("%s %.4f" % (l, k[l]) for l in LEGS)))
    return {"k": k, "sd_log": sd, "p0": p0, "_bars": None}


def models_of(inst: str) -> tuple:
    return ("c", "b", "a", "zero") if INSTR[inst]["dy"] is not None else ("c", "b", "zero")


# ----------------------------------------------------------------------------- one config
def config_cell(inst: str, sp: dict, sym: str, tape: dict, bars, k: float, a_ns: int, b_ns: int, log=print, keep_legs: bool = False, models=None) -> dict:
    t0 = time.time()
    cfg = T.sources(sym, "mid")["cfg"]
    upl, upl_src = X.fx_usd_per_pip(sym, cfg)
    M = upl / (sp["contract"] * k)
    tp = machine_tape(tape, sp, a_ns, b_ns, k, M)
    years = (b_ns - a_ns) / NS / YEAR
    runs, rowsd = X.run_config(tp, bars, cfg)
    t_run = time.time() - t0
    dy = INSTR[inst]["dy"]
    out = {"inst": inst, "sym": sym, "k": k, "M": M, "usd_pip_lot": upl, "ticks": int(tp["N"]), "years": years, "run_s": t_run,
           "baskets": {s: int(runs[s]["close"].size) for s in runs}, "orders": {s: int(runs[s]["levels"].sum()) for s in runs},
           "kmax": {s: int(runs[s]["levels"].max()) if runs[s]["levels"].size else 0 for s in runs},
           "ctr": {s: {k_: int(v) for k_, v in runs[s]["ctr"].items()} if isinstance(runs[s].get("ctr"), dict) else None for s in runs},
           "fin": {}, "m": {}}
    legs = {}
    for model in (models or models_of(inst)):
        ser = {}
        for s in runs:
            tp2 = overlay(tp, sp, a_ns, b_ns, s, model, dy)
            ser[s] = X.side_series(tp2, runs[s], s, "fin", pct=1.0)
            out["fin"].setdefault(model, {})[s] = {"closed": ser[s]["swap_closed"], "terminal": ser[s]["swap_terminal"], "total": ser[s]["swap_total"],
                                                   "price": ser[s]["price"]}
        for arm in ARMS:
            lg = X.arm_leg(tp, ser, arm, sp["lev"])
            out["m"]["%s_%s" % (arm, model)] = L5.money(lg, years)
            if keep_legs:
                legs["%s_%s" % (arm, model)] = lg
    out["seconds"] = time.time() - t0
    log("[t664] %s %s: k %.4f M %.3f, %d ticks, baskets L %d S %d, buy c %s b %s | two c %s b %s, %.0f s" % (
        inst, sym, k, M, tp["N"], out["baskets"]["long"], out["baskets"]["short"], _f(out["m"]["buy_c"]["yearly"]), _f(out["m"]["buy_b"]["yearly"]),
        _f(out["m"]["two_c"]["yearly"]), _f(out["m"]["two_b"]["yearly"]), out["seconds"]))
    del tp, runs, rowsd
    return (out, legs) if keep_legs else (out, None)


def cell_path(inst: str, win: str, sym: str, tag: str = "") -> str:
    return os.path.join(CACHE, inst, "%s%s_%s.json" % (tag, win, sym))


def legs_path(inst: str, win: str, sym: str, tag: str = "") -> str:
    return os.path.join(CACHE, inst, "%s%s_%s.legs.json.gz" % (tag, win, sym))


def run_inst(inst: str, wins=("w1", "w2"), syms=LEGS, log=print, skip_done: bool = True, tag: str = "", spread=None, models=None) -> dict:
    """tag: a prefix of the cell files ('pct_' / 'cen_'); spread: replace the tape's ask by bid + spread (price units, the Robo census spread);
    models: the financing models booked in the cell (default models_of)."""
    sp = spec_of(inst)
    I = INSTR[inst]
    sc = scales(inst, log=log)
    out = {}
    for win in wins:
        a_day, b_day = WINDOWS[win]
        a_ns, b_ns = _ns(a_day), _ns(b_day)
        ok, miss = coverage_ok(I["feed"], I["ticks"], a_ns - WARM_S * NS, b_ns)
        if not ok:
            log("[t664] %s %s: tape incomplete, %d months missing (first %s) - not run" % (inst, win, len(miss), miss[0]))
            out[win] = {"missing": ["%04d-%02d" % m for m in miss]}
            continue
        todo = [s for s in syms if not (skip_done and os.path.exists(cell_path(inst, win, s, tag)))]
        if not todo:
            continue
        tape = read_tape(inst, sp, a_ns - WARM_S * NS, b_ns, log=log)
        if spread is not None:
            tape["ask"] = np.round(tape["bid"] + spread, int(round(-math.log10(sp["tick"]))))
            tape["raw_spread"] = float(spread)
        bars = X.h1_bars(tape["tn"], tape["bid"])
        i0 = int(np.searchsorted(tape["tn"], a_ns))
        p_start = float(tape["bid"][i0])
        factor = 1.0 if win == "w1" else p_start / sc["p0"]
        for sym in todo:
            c, legs = config_cell(inst, sp, sym, tape, bars, sc["k"][sym] * factor, a_ns, b_ns, log=log, keep_legs=True, models=models)
            c.update({"win": win, "window": [a_day, b_day], "p_start": p_start, "k_factor": factor, "spec": sp, "sd_log": sc["sd_log"],
                      "p0": sc["p0"], "tape_spread": tape["raw_spread"]})
            c["tag"], c["spread_override"] = tag, spread
            os.makedirs(os.path.dirname(cell_path(inst, win, sym, tag)), exist_ok=True)
            with io.open(cell_path(inst, win, sym, tag), "w", encoding="utf-8") as f:
                json.dump(c, f, ensure_ascii=False, indent=1, default=float)
            with gzip.open(legs_path(inst, win, sym, tag), "wt", encoding="utf-8") as f:
                json.dump({k_: v for k_, v in legs.items() if k_.startswith("buy_")}, f, default=float)
            out.setdefault(win, {})[sym] = c
        del tape, bars
    return out


# ----------------------------------------------------------------------------- the FX comparator (window 1 only)
def fx_w1() -> dict:
    """{leg: {c: money, b: money}} of the mid FX legs on the replica (T-657, = the engine documents to 0.1 percent)."""
    with io.open(os.path.join(ROOT, "logs", "t657", "report.json"), encoding="utf-8") as f:
        R = json.load(f)
    return {s: R["win"]["mid"]["fx_leg"][s] for s in LEGS}


def fx_w2() -> dict:
    """No honest FX comparator on window 2 (see COMPARATOR in the header): always empty."""
    return {}


# ----------------------------------------------------------------------------- the judged mini-run
def mini(log=print) -> dict:
    inst, syms, a_day, b_day = MINI
    sp = spec_of(inst)
    sc = scales(inst, log=log)
    a_ns, b_ns = _ns(a_day), _ns(b_day)
    tape = read_tape(inst, sp, a_ns - WARM_S * NS, b_ns, log=log)
    bars = X.h1_bars(tape["tn"], tape["bid"])
    with io.open(os.path.join(ROOT, "logs", "t654", "win_2015-01-20_2022-05-01", "study.json"), encoding="utf-8") as f:
        st = json.load(f)
    res = {"cells": {}, "checks": {}}
    for sym in syms:
        c, _ = config_cell(inst, sp, sym, tape, bars, sc["k"][sym], a_ns, b_ns, log=log)
        res["cells"][sym] = c
        res["checks"][sym] = {"k_vs_t654": abs(c["k"] - st["cells"][sym]["k"]), "M_vs_t654": abs(c["M"] - st["cells"][sym]["M"])}
    # (1) the long side of the two-sided pair run = T-657's long-only run: the EURUSD buy arm against logs/t657/mini.json
    e = res["cells"]["EURUSD"]["m"]
    res["checks"]["t657_mini"] = {m: (e["buy_%s" % m]["yearly"], T657_MINI[m], abs(e["buy_%s" % m]["yearly"] - T657_MINI[m])) for m in ("c", "b", "a")}
    # (2) the changed path: the SHORT side's financing per model (Robo -1.8 pays, fair +USD receives) and the two-sided arm
    res["checks"]["short_fin"] = {s: {m: res["cells"][s]["fin"][m]["short"]["total"] for m in ("c", "b", "a")} for s in syms}
    # (3) the generic night set equals T-657's (Friday x3) on the window
    import t657_fair_carry as F
    R1, w1 = nights(a_ns, b_ns, 5)
    R2, w2 = F.idx_nights(a_ns, b_ns)
    res["checks"]["nights_equal_t657"] = bool(np.array_equal(R1, R2) and np.array_equal(w1, w2))
    with io.open(os.path.join(CACHE, "mini.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1, default=float)
    return res


def mini_metal(log=print, inst: str = "XAUUSD", sym: str = "EURUSD", a_day: str = "2015-01-20", b_day: str = "2016-01-20") -> dict:
    """Judged mini-run of the metal path: one config, one year. The numbers that could only appear if the metal path fired: the contract
    and point (100 / 0.01 for gold), the margin 1:500, the (c) swap booked on the long side in points x point x contract per lot per night
    (cross-checked below against the booked total), the (b) sign of both sides, the Wednesday triple."""
    sp = spec_of(inst)
    sc = scales(inst, log=log)
    a_ns, b_ns = _ns(a_day), _ns(b_day)
    tape = read_tape(inst, sp, a_ns - WARM_S * NS, b_ns, log=log)
    bars = X.h1_bars(tape["tn"], tape["bid"])
    c, _ = config_cell(inst, sp, sym, tape, bars, sc["k"][sym], a_ns, b_ns, log=log)
    R, w = nights(a_ns, b_ns, sp["triple"])
    res = {"inst": inst, "sym": sym, "cell": c, "spec": sp, "n_nights": int(R.size), "triple_nights": int((w == 3).sum()),
           "w_sum": float(w.sum()), "price_first": float(tape["bid"][np.searchsorted(tape["tn"], a_ns)])}
    with io.open(os.path.join(CACHE, "mini_%s.json" % inst), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1, default=float)
    return res


def judge_mini_metal(res: dict) -> list:
    sp, c = res["spec"], res["cell"]
    f = c["fin"]
    L = ["  %s %s config, one year: contract %g point %g tick %g margin 1:%s swap mode %d long %g short %g triple day %d (Wednesday = 3)" % (
        res["inst"], res["sym"], sp["contract"], sp["point"], sp["tick"], sp["lev"], sp["swap_mode"], sp["swap_long"], sp["swap_short"], sp["triple"]),
        "  nights %d, of them triple %d, weight sum %.0f; first bid %.2f; lots-per-FX-lot M %.4f (k %.5f); baskets L %d S %d" % (
            res["n_nights"], res["triple_nights"], res["w_sum"], res["price_first"], c["M"], c["k"], c["baskets"]["long"], c["baskets"]["short"]),
        "  financing booked long: (c) %.1f (b) %.1f (zero) %.1f; short: (c) %.1f (b) %.1f (zero) %.1f" % tuple(
            f[m][s]["total"] for s in ("long", "short") for m in ("c", "b", "zero")),
        "  signs: (c) long negative %s, (c) short positive %s, (b) long negative %s, (b) short positive %s" % (
            f["c"]["long"]["total"] < 0, f["c"]["short"]["total"] > 0, f["b"]["long"]["total"] < 0, f["b"]["short"]["total"] > 0),
        "  yearly buy: (c) %s (b) %s (zero) %s | two: (c) %s (b) %s" % tuple(_f(c["m"][k]["yearly"]) for k in ("buy_c", "buy_b", "buy_zero", "two_c", "two_b"))]
    return L


def judge_mini(res: dict) -> list:
    L = []
    t = res["checks"]["t657_mini"]
    ok1 = all(v[2] < 1e-9 for v in t.values())
    L.append("  (1) EURUSD config buy-only = T-657's long-only run on the same year: c %s / %s, b %s / %s, a %s / %s -> %s" % (
        _f(t["c"][0], 6), _f(t["c"][1], 6), _f(t["b"][0], 6), _f(t["b"][1], 6), _f(t["a"][0], 6), _f(t["a"][1], 6), "IDENTICAL" if ok1 else "DIFFERENT"))
    for s, v in res["checks"]["short_fin"].items():
        L.append("  (2) %s short-side financing total: (c) %.2f (b) %.2f (a) %.2f - the sign of (b) / (a) shows the short path booked +USD" % (
            s, v["c"], v["b"], v["a"]))
    for s in res["cells"]:
        ck = res["checks"][s]
        L.append("  (3) %s k %.6f M %.4f; |k - T-654| %.2e |M - T-654| %.2e; two-sided c %s b %s" % (
            s, res["cells"][s]["k"], res["cells"][s]["M"], ck["k_vs_t654"], ck["M_vs_t654"], _f(res["cells"][s]["m"]["two_c"]["yearly"]),
            _f(res["cells"][s]["m"]["two_b"]["yearly"])))
    L.append("  (4) the generic night set (triple day from the census, 5 = Friday) equals T-657's idx_nights: %s" % res["checks"]["nights_equal_t657"])
    return L


# ----------------------------------------------------------------------------- the report
def load_cells(inst: str, win: str, tag: str = "") -> dict:
    out = {}
    for s in LEGS:
        p = cell_path(inst, win, s, tag)
        if os.path.exists(p):
            with io.open(p, encoding="utf-8") as f:
                out[s] = json.load(f)
    return out


def load_legs(inst: str, win: str, sym: str, tag: str = "") -> dict:
    with gzip.open(legs_path(inst, win, sym, tag), "rt", encoding="utf-8") as f:
        legs = json.load(f)
    for lg in legs.values():
        lg["hours"] = [tuple(h) for h in lg["hours"]]
        lg["cycles"] = [tuple(c) for c in lg["cycles"]]
    return legs


def word(p: dict, r: dict) -> str:
    import t640_own_take as S0
    return S0.word(p, r, TIE)


def half(p: dict, r: dict) -> str:
    import t640_own_take as S0
    return S0.half_moved(p, r)


def compute(insts) -> dict:
    import leg_or_law as LL
    fx = {"w1": fx_w1(), "w2": fx_w2()}
    R = {"fx": fx, "inst": {}}
    for inst in insts:
        for win in WINDOWS:
            cells = load_cells(inst, win)
            if len(cells) < len(LEGS):
                I = INSTR[inst]
                a_ns, b_ns = _ns(WINDOWS[win][0]), _ns(WINDOWS[win][1])
                ok, miss = coverage_ok(I["feed"], I["ticks"], a_ns - WARM_S * NS, b_ns)
                R["inst"].setdefault(inst, {})[win] = {"n": len(cells), "miss": ["%04d-%02d" % m for m in miss]}
                continue
            W = {"n": len(cells), "cells": cells, "med": {}, "fin_word": {}, "vs_fx": {}, "law": {}}
            for arm in ARMS:
                for m in models_of(inst):
                    W["med"]["%s_%s" % (arm, m)] = _med([cells[s]["m"]["%s_%s" % (arm, m)]["yearly"] for s in LEGS])
                for m in [x for x in models_of(inst) if x not in ("c", "zero")]:
                    ws = {s: word(cells[s]["m"]["%s_c" % arm], cells[s]["m"]["%s_%s" % (arm, m)]) for s in LEGS}
                    W["fin_word"]["%s_%s" % (arm, m)] = ws
                    eff = {s: cells[s]["m"]["%s_%s" % (arm, m)]["yearly"] - cells[s]["m"]["%s_c" % arm]["yearly"] for s in LEGS}
                    W["law"]["%s_%s_vs_c" % (arm, m)] = LL.judge(eff, material=MATERIAL, name="%s %s %s (%s) vs (c)" % (inst, win, arm, m))
                for m in ("c", "b"):
                    fxw = fx[win]
                    if len(fxw) < len(LEGS):
                        continue
                    ws = {s: word(fxw[s][m], cells[s]["m"]["%s_%s" % (arm, m)]) for s in LEGS}
                    W["vs_fx"]["%s_%s" % (arm, m)] = ws
                    eff = {s: cells[s]["m"]["%s_%s" % (arm, m)]["yearly"] - fxw[s][m]["yearly"] for s in LEGS}
                    W["law"]["%s_%s_vs_fx" % (arm, m)] = LL.judge(eff, material=MATERIAL, name="%s %s %s (%s) vs own FX leg (%s)" % (inst, win, arm, m, m))
            # the 7 configs on one account, buy-only (reference)
            try:
                legs = {s: load_legs(inst, win, s) for s in LEGS}
                years = cells[LEGS[0]]["years"]
                W["acct"] = {m: L5.money(L5.joint([legs[s]["buy_%s" % m] for s in LEGS]), years) for m in models_of(inst) if m != "zero"}
            except (OSError, KeyError):
                W["acct"] = None
            R["inst"].setdefault(inst, {})[win] = W
    for win in WINDOWS:
        if len(fx[win]) == len(LEGS):
            R.setdefault("fx_med", {})[win] = {m: _med([fx[win][s][m]["yearly"] for s in LEGS]) for m in ("c", "b")}
    R["pin"] = pin_t657(R)
    return R


def pin_t657(R: dict):
    """THE CONTROL: US500 window 1, buy-only, (c) / (b) / (a) per config against T-657's long-only runs (logs/t657/report.json): the
    largest relative gap of income, floor and yearly, and the trades."""
    W = R["inst"].get("US500", {}).get("w1") or {}
    if "cells" not in W:
        return None
    with io.open(os.path.join(ROOT, "logs", "t657", "report.json"), encoding="utf-8") as f:
        ref = json.load(f)["win"]["mid"]["cfg"]
    gap, same_trades = 0.0, True
    for s in LEGS:
        for m in ("c", "b", "a"):
            a, b = W["cells"][s]["m"]["buy_%s" % m], ref[s]["m"][m]
            gap = max(gap, abs(a["yearly"] - b["yearly"]), abs(a["income"] - b["income"]) / abs(b["income"]), abs(a["floor"] - b["floor"]) / b["floor"])
            same_trades &= a["trades"] == b["trades"]
    return {"max_gap": gap, "same_trades": bool(same_trades)}


def _mrow(name: str, m: dict, wb: str):
    return (name, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": m["trades"], "cycles": m["trades"]},
            [{"profit": m["closed"], "closed": True, "close_time": wb}, {"profit": m["terminal"], "closed": False, "open_time": None}])


def verdict_tables(R: dict) -> list:
    import verdict_table as VT
    L = []
    for inst, WW in R["inst"].items():
        for win, W in WW.items():
            if "cells" not in W:
                continue
            wa, wb = WINDOWS[win]
            for arm in ARMS:
                for s in LEGS:
                    c = W["cells"][s]
                    rows = [_mrow("control", c["m"]["%s_c" % arm], wb)] + [_mrow("(%s)" % m, c["m"]["%s_%s" % (arm, m)], wb)
                                                                           for m in models_of(inst) if m not in ("c",)]
                    fxw = R["fx"][win].get(s)
                    if fxw:
                        rows += [_mrow("FX %s (c)" % s, fxw["c"], wb), _mrow("FX %s (b)" % s, fxw["b"], wb)]
                    L.append(VT.render(rows, date_to=wb, deposit=1e18, title=(
                        "T-664 %s %s config, %s, %s..%s, margin 1:%s, financing accrued: control = (c) Robo terms; arms (b) fair, %s'zero' = "
                        "price only (decomposition, not a lever); the FX rows = the same config on its own FX leg (mid legs; window 2 out of "
                        "sample), reference." % (inst, s, arm, wa, wb, c["spec"]["lev"], "(a) futures-like, " if "a" in models_of(inst) else ""))))
    return L


def score(R: dict, census: dict) -> list:
    out = []
    robo = {r["name"]: r for r in census["terminals"]["robo"]["symbols"]}
    nonfx = [r for r in robo.values() if r["group"] in ("indices", "metals", "energies", "agriculture")]
    long_ok = [r for r in nonfx if r.get("markup_long") is not None and r["markup_long"] >= 5.0]
    short_ok = [r for r in nonfx if r.get("markup_short") is not None and r["markup_short"] > 0]
    r1 = len(long_ok) == len(nonfx) and len(short_ok) == len(nonfx)
    out.append(("R1", "MISSED" if not r1 else "HIT", "long markup >= 5 on %d of %d index / commodity CFDs (%s); the short side receives less than "
                "the policy rate on %d of %d" % (len(long_ok), len(nonfx), ", ".join("%s %.2f" % (r["name"], r["markup_long"]) for r in
                                                                                    sorted(nonfx, key=lambda r: r["name"])), len(short_ok), len(nonfx))))
    w1 = {i: W.get("w1") for i, W in R["inst"].items()}
    run = {i: W for i, W in w1.items() if W and "med" in W}
    c_beats = {i: W["med"]["buy_c"] > FX_MED_W1 for i, W in run.items()}
    b_beats = {i: W["med"]["buy_b"] > FX_MED_W1 for i, W in run.items()}
    idx_run = [i for i in run if INSTR[i]["kind"] == "index"]
    part1 = not any(c_beats.values())
    part2 = sum(b_beats[i] for i in idx_run) >= len(idx_run) / 2.0 if idx_run else None
    out.append(("R2", ("PARTIAL HIT" if part1 and part2 else "MISSED") + (" (on %d of %d instruments: %s; the rest have no tape yet)" % (
        len(run), len(INSTR), ",".join(run)) if len(run) < len(INSTR) else ""),
        "buy-only median yearly on 2015-01..2022-05, (c) / (b) vs the FX leg median %.3f: %s" % (FX_MED_W1, "; ".join(
            "%s %s / %s" % (i, _f(W["med"]["buy_c"]), _f(W["med"]["buy_b"])) for i, W in run.items()))))
    en = [r for r in robo.values() if r["group"] == "energies"]
    out.append(("R3", "NOT SCORED", "energies on Robo ECN: %s (trade mode 3 = close only: no new position can be opened); no soft or agricultural "
                "CFD on any of the three terminals; the Dukascopy oil tapes were not downloaded or roll-checked (last in the queue)" % (
                    ", ".join("%s mode %s" % (r["name"], r["trade_mode"]) for r in en))))
    met = [robo[n] for n in ("XAUUSD", "XAGUSD", "XAUEUR") if n in robo]
    fxm = [r for r in robo.values() if r["group"] == "fx"]
    fx_ml = _med([r.get("markup_long") for r in fxm])
    fx_ms = _med([r.get("markup_short") for r in fxm])
    both_neg = [r["name"] for r in met if r["swap_long"] < 0 and r["swap_short"] < 0]
    reps = []
    for mn in ("XAUUSD", "XAGUSD"):
        for wn in ("w1", "w2"):
            W = R["inst"].get(mn, {}).get(wn)
            if W and "med" in W:
                reps.append("%s %s buy-only median (c) %s (b) %s, (b)-(c) %+.3f, two-sided (c) %s (b) %s%s" % (
                    mn, wn, _f(W["med"]["buy_c"]), _f(W["med"]["buy_b"]), W["med"]["buy_b"] - W["med"]["buy_c"], _f(W["med"]["two_c"]),
                    _f(W["med"]["two_b"]), " (FX median (c) %.3f)" % FX_MED_W1 if wn == "w1" else ""))
    out.append(("R4", "MISSED on the terms half" if not both_neg else "PARTLY",
                "Robo metals swap long / short: %s - the short side is POSITIVE on all three (not negative both ways); markup long / short "
                "%s against the FX median %.2f / %.2f; the replica half: %s" % (
                    ", ".join("%s %g / %g" % (r["name"], r["swap_long"], r["swap_short"]) for r in met),
                    ", ".join("%s %.2f / %.2f" % (r["name"], r["markup_long"], r["markup_short"]) for r in met), fx_ml or 0, fx_ms or 0,
                    "; ".join(reps) if reps else "not run")))
    return out


def render(R: dict, census: dict, now: str = "", mini_lines=None) -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t664_replica.py --report, %s (time by date); the T-653 replica (t653 / t654 / t655 / t657 imported, never "
         "edited) on the Dukascopy tick tapes on D: re-quantized to the Robo tick; Robo terms from docs/reports/T664_census.json (read %s); "
         "policy rates docs/data/cb_policy_rates.csv; FX comparator: the mid legs of window 1 only (logs/t657/report.json; window 2 has none - "
         "the mid configs ARE the 2022-26 champions); zero engine runs; local only." % (now, census.get("read_at")), "",
         "T-664 STAGE 3: ROBO NON-FX CFDs ON THE FAITHFUL REPLICA - 7 TRANSFERRED CONFIGS, BUY-ONLY AND BOTH SIDES, ROBO TERMS VS FAIR FINANCING", ""]
    if mini_lines:
        L.append("THE JUDGED MINI-RUN (US500, EURUSD and USDJPY configs, 2015-01-20..2016-01-20):")
        L += mini_lines
        L.append("")
    L.append("TAPE NOTE (found here, 2026-11-04): 100 of the 132 USATECHIDXUSD month files on D: store time as timestamp[us], the rest and all "
             "USA500IDXUSD files as [ns]; t653.read_ticks casts the column straight to int64, so a [us] file comes back in microseconds and its "
             "ticks fall before any window - the first USTEC run here kept 61 M of 327 M ticks without an error (its cells were deleted and "
             "re-run). This file reads the tape with the column cast to [ns] first and refuses a tick outside the asked span. Any other reader "
             "of the USTEC cache through t653.read_ticks has the same hole.")
    L.append("")
    if R.get("pin"):
        L.append("THE CONTROL: US500 window 1 buy-only (c) / (b) / (a), 7 configs, against T-657's runs (logs/t657/report.json): largest relative "
                 "gap of income, floor or yearly %.2e, trades identical: %s" % (R["pin"]["max_gap"], R["pin"]["same_trades"]))
        L.append("")
    L.append("SUMMARY (median of the 7 configs; yearly = liquidation income / piggy floor per year; trades = closed baskets, sum of 7 configs; "
             "a summary of the verdict tables below)")
    L.append("   %-7s %-3s %-4s %-6s %8s %8s %8s %8s | %-24s %-24s | %7s | %s" % ("inst", "win", "arm", "margin", "(c)", "(b)", "(a)", "price",
                                                                         "(b) vs (c) won/lost/tie", "vs own FX (c) w/l/t", "trades", "word (b) vs (c) / vs FX (c)"))
    for inst, WW in R["inst"].items():
        for win in WINDOWS:
            W = WW.get(win) or {}
            if "cells" not in W:
                L.append("   %-7s %-3s not run: %s" % (inst, win, ("Dukascopy tape on D: misses %d of the months the window needs (first %s); "
                                                                     "%d of 7 configs" % (len(W["miss"]), W["miss"][0], W.get("n", 0))) if W.get("miss")
                                                         else "%d of 7 configs done" % W.get("n", 0)))
                continue
            for arm in ARMS:
                fw = W["fin_word"].get("%s_b" % arm, {})
                vf = W["vs_fx"].get("%s_c" % arm, {})
                cnt = lambda ws: "%d/%d/%d" % tuple(sum(1 for v in ws.values() if v == x) for x in ("won", "lost", "tie")) if ws else "-"  # noqa: E731
                tr = sum(W["cells"][s]["baskets"]["long"] + (W["cells"][s]["baskets"]["short"] if arm == "two" else 0) for s in LEGS)
                lw = W["law"].get("%s_b_vs_c" % arm, {}).get("verdict", "-")
                lf = W["law"].get("%s_c_vs_fx" % arm, {}).get("verdict", "-")
                L.append("   %-7s %-3s %-4s 1:%-4s %8s %8s %8s %8s | %-24s %-24s | %7d | %s / %s" % (
                    inst, win, arm, W["cells"][LEGS[0]]["spec"]["lev"], _f(W["med"].get("%s_c" % arm)), _f(W["med"].get("%s_b" % arm)),
                    _f(W["med"].get("%s_a" % arm)), _f(W["med"].get("%s_zero" % arm)), cnt(fw), cnt(vf), tr, lw, lf))
    for win in WINDOWS:
        fm = R.get("fx_med", {}).get(win)
        L.append("   FX mid legs %s: median single leg (c) %s (b) %s%s" % (win, _f(fm["c"]) if fm else "-", _f(fm["b"]) if fm else "-",
                                                                         "" if win == "w1" else " - NONE: the mid configs are the 2022-26 champions, in-sample there (DEBT T-662)"))
    L.append("")
    L.append("PER CONFIG (yearly; income / floor in the profit currency; trades = baskets long + short)")
    for inst, WW in R["inst"].items():
        for win in WINDOWS:
            W = WW.get(win) or {}
            if "cells" not in W:
                continue
            L.append("  %s %s %s..%s, margin 1:%s, k factor %s, tape median raw spread %s" % (
                inst, win, WINDOWS[win][0], WINDOWS[win][1], W["cells"][LEGS[0]]["spec"]["lev"], _f(W["cells"][LEGS[0]]["k_factor"], 3),
                _f(W["cells"][LEGS[0]]["tape_spread"], 3)))
            L.append("    %-7s %7s %8s | %-26s %-26s %-26s | %-26s %-26s | %-15s %-15s" % (
                "config", "k", "M", "buy (c) inc/floor", "buy (b)", "buy (a)", "two (c)", "two (b)", "FX (c)", "FX (b)"))
            for s in LEGS:
                c = W["cells"][s]
                m = c["m"]
                fxw = R["fx"][win].get(s)
                cell = lambda x: "-" if x is None else "%s (%.0f/%.0f)" % (_f(x["yearly"]), x["income"], x["floor"])  # noqa: E731
                L.append("    %-7s %7.4f %8.3f | %-26s %-26s %-26s | %-26s %-26s | %-15s %-15s  trades %d/%d" % (
                    s, c["k"], c["M"], cell(m["buy_c"]), cell(m["buy_b"]), cell(m.get("buy_a")), cell(m["two_c"]), cell(m["two_b"]),
                    _f(fxw["c"]["yearly"]) if fxw else "-", _f(fxw["b"]["yearly"]) if fxw else "-", c["baskets"]["long"], c["baskets"]["short"]))
            if W.get("acct"):
                L.append("    7 configs on ONE account, buy-only: %s" % "; ".join("(%s) %s (%.0f/%.0f)" % (m, _f(v["yearly"]), v["income"], v["floor"])
                                                                                for m, v in W["acct"].items()))
            fin = {m: sum(W["cells"][s]["fin"][m]["long"]["total"] for s in LEGS) for m in models_of(inst)}
            fins = {m: sum(W["cells"][s]["fin"][m]["short"]["total"] for s in LEGS) for m in models_of(inst)}
            L.append("    financing booked, sum of 7 configs: long %s; short %s" % (
                ", ".join("(%s) %.0f" % (m, v) for m, v in fin.items()), ", ".join("(%s) %.0f" % (m, v) for m, v in fins.items())))
            for key, j in sorted(W["law"].items()):
                L.append("    leg_or_law %-22s %s (positive %s of %s, p %.3f)" % (key, j["verdict"], j["pos"], j["n_signed"], j["p_sign"]))
            L.append("")
    L.append("PREDICTIONS (docs/tasks.yaml T-664 predict_1104, written before any number)")
    for k_, verdict, txt in score(R, census):
        p = [x for x in PRED if x[0] == k_][0]
        L.append("  %s (p=%.2f) %s" % (k_, p[1], p[2]))
        L.append("      -> %s: %s" % (verdict, txt))
    L.append("")
    L.append("VERDICT TABLES (scripts/verdict_table.py, one per instrument x window x arm x config)")
    L += verdict_tables(R)
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(c, m):
        if not c:
            fails.append(m)

    # nights: Friday x3 = T-657's set; Wednesday x3 lands on 00:00 Thursday
    import t657_fair_carry as F
    a, b = _ns("2015-01-20"), _ns("2015-03-20")
    R5, w5 = nights(a, b, 5)
    R0, w0 = F.idx_nights(a, b)
    check(np.array_equal(R5, R0) and np.array_equal(w5, w0), "Friday triple = T-657 idx_nights")
    R3, w3 = nights(a, b, 3)
    wd3 = ((R3[w3 == 3] // DAY_NS) + 3) % 7
    check(np.array_equal(R3, R5) and set(wd3.tolist()) == {3} and (w3 == 3).sum() >= 8, "Wednesday triple at 00:00 Thursday (weekday 3)")
    check(np.all((((R5 // DAY_NS) + 3) % 7 >= 1) & (((R5 // DAY_NS) + 3) % 7 <= 5)), "rollovers 00:00 Tue..Sat only")
    # financing models
    sp5 = {"swap_mode": 5, "swap_long": -8.6, "swap_short": -1.8, "point": 0.1, "ccy": "USD"}
    Rr = np.array([_ns("2020-03-10"), _ns("2023-01-10")])
    check(np.allclose(fin_pct(sp5, "c", "long", Rr, [1, 1]), -8.6) and np.allclose(fin_pct(sp5, "c", "short", Rr, [1, 1]), -1.8), "(c) mode 5 = the census percent")
    rb = fin_pct(sp5, "b", "long", Rr, [1, 1])
    check(rb[0] < 0 and abs(rb[1] + rate_at("USD", Rr)[1]) < 1e-12 and np.allclose(fin_pct(sp5, "b", "short", Rr, [1, 1]), -rb), "(b) long -r, short +r")
    check(np.allclose(fin_pct(sp5, "a", "long", Rr, [1, 1], dy=1.8), rb + 1.8), "(a) = (b) + DY on the long")
    sp1 = {"swap_mode": 1, "swap_long": -60.0, "swap_short": 19.0, "point": 0.01, "ccy": "USD"}
    pc = fin_pct(sp1, "c", "long", Rr, [4000.0, 2000.0])
    check(np.allclose(pc / 100.0 / 360.0 * np.array([4000.0, 2000.0]) * 100.0, -60 * 0.01 * 100.0), "(c) mode 1: pct x price / 36000 x contract = points x point x contract per night")
    try:
        fin_pct(sp5, "a", "long", Rr, [1, 1])
        check(False, "(a) without DY refused")
    except ValueError:
        pass
    check(models_of("US500") == ("c", "b", "a", "zero") and models_of("USTEC") == ("c", "b", "zero"), "(a) only where a DY is stated")
    # the overlay books exactly pct / 100 / 360 x w x price x C through t654.swap_post on a constructed run
    tn = (np.arange(0, 10 * 86400, 600) * NS + _ns("2015-01-19")).astype(np.int64)
    bid = np.full(tn.size, 2000.0)
    ask = bid + 0.5
    tp = machine_tape({"tn": tn, "bid": bid, "ask": ask}, {"digits": 1, "contract": 1.0, "ccy": "USD", "robo": "X"}, int(tn[0]), int(tn[-1]) + 1, 1.0, 2.0)
    sp = dict(sp5, triple=5)
    tp2 = overlay(tp, sp, int(tn[0]), int(tn[-1]) + 1, "long", "c")
    Rn, wn = nights(int(tn[0]), int(tn[-1]) + 1, 5)
    check(np.allclose(tp2["W"]["fin"], wn * -8.6) and np.allclose(tp2["conv"]["long"]["rate"], 2000.0 * 2.0), "overlay: weights x pct, price x M x contract")
    # coverage
    with __import__("tempfile").TemporaryDirectory() as td:
        for mo in ("2015-01", "2015-02"):
            p = os.path.join(td, "FEED_%s-01_x_ab.parquet" % mo)
            open(p, "wb").close()
        os.rename(os.path.join(td, "FEED_2015-01-01_x_ab.parquet"), os.path.join(td, "FEED_2015-01-01_2015-02-01_ab.parquet"))
        os.rename(os.path.join(td, "FEED_2015-02-01_x_ab.parquet"), os.path.join(td, "FEED_2015-02-01_2015-03-01_ab.parquet"))
        open(os.path.join(td, "FEED_2015-01-01_2015-02-01_ab.parquet.quality.json"), "w").close()
        open(os.path.join(td, "FEED_2015-02-01_2015-03-01_ab.parquet.quality.json"), "w").close()
        ok, miss = coverage_ok("FEED", td, _ns("2015-01-05"), _ns("2015-03-10"))
        check(not ok and miss == [(2015, 3)], "coverage: a missing month is named")
        ok, miss = coverage_ok("FEED", td, _ns("2015-01-05"), _ns("2015-03-01"))
        check(ok, "coverage: a window ending on a month boundary needs no next month")
    # a [us] time column is read as nanoseconds (the USTEC cache mixes [us] and [ns] files)
    import pandas as pd
    with __import__("tempfile").TemporaryDirectory() as td:
        p = os.path.join(td, "u.parquet")
        t = pd.to_datetime(["2015-01-05 10:00:00", "2015-01-05 10:00:01"]).astype("datetime64[us]")
        pd.DataFrame({"time": t, "bid": [1.0, 2.0], "ask": [1.5, 2.5]}).to_parquet(p)
        tnu, _b, _a = read_ticks_ns(p, _ns("2015-01-01"), _ns("2015-02-01"))
        check(tnu.size == 2 and int(tnu[0]) == _ns("2015-01-05") + 36000 * NS, "a [us] file reads as nanoseconds")
    # spec from the census
    if os.path.exists(CENSUS):
        s = spec_of("US500")
        check(s["lev"] == 100 and s["swap_long"] == -8.6 and s["triple"] == 5 and s["tick"] == 0.1 and s["contract"] == 1.0, "US500 spec from the census")
        ag = spec_of("XAGUSD")
        check(ag["lev"] == 250 and ag["contract"] == 5000.0 and ag["tick"] == 0.001 and ag["swap_long"] == -13.0 and ag["triple"] == 3, "XAGUSD spec: 1:250, 5000 oz, 0.001")
        g = spec_of("XAUUSD")
        check(g["swap_mode"] == 1 and g["triple"] == 3 and g["lev"] == 500 and g["contract"] == 100.0, "XAUUSD spec: points, Wednesday, 1:500")
    # the scoring of R1 / R4 on a constructed census
    cen = {"terminals": {"robo": {"symbols": [
        {"name": "A", "group": "indices", "markup_long": 4.7, "markup_short": 5.7, "swap_long": -8.6, "swap_short": -1.8, "trade_mode": 4},
        {"name": "XAUUSD", "group": "metals", "markup_long": 1.5, "markup_short": 2.2, "swap_long": -60, "swap_short": 19, "trade_mode": 4},
        {"name": "BRENT", "group": "energies", "markup_long": 2.1, "markup_short": 6.9, "swap_long": -6, "swap_short": -3, "trade_mode": 3},
        {"name": "EURUSD", "group": "fx", "markup_long": 1.0, "markup_short": 1.0, "swap_long": -9.8, "swap_short": 1.9, "trade_mode": 4}]}}}
    sc = dict((k_, (v, t)) for k_, v, t in score({"inst": {}}, cen))
    check(sc["R1"][0] == "MISSED" and "close only" in sc["R3"][1] and sc["R4"][0].startswith("MISSED"), "R1 missed below 5, R3 names close-only, R4 positive short")
    print("self-test: %d failures" % len(fails))
    for f in fails:
        print("  FAIL", f)
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--mini-metal", default=None, help="INST[,SYM]: the judged mini-run of the metal path")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--inst", default="US500,USTEC")
    ap.add_argument("--win", default="w1,w2")
    ap.add_argument("--tag", default="", help="cell file prefix of a variant run (pct_ / cen_)")
    ap.add_argument("--spread", type=float, default=None, help="replace the tape ask by bid + this (the Robo census spread, price units)")
    ap.add_argument("--models", default="", help="comma list of financing models for a variant run")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--now", default="")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    os.makedirs(CACHE, exist_ok=True)
    if a.mini:
        res = mini()
        print("\n".join(judge_mini(res)))
        return 0
    if a.mini_metal:
        parts = a.mini_metal.split(",")
        print(chr(10).join(judge_mini_metal(mini_metal(inst=parts[0], sym=parts[1] if len(parts) > 1 else "EURUSD"))))
        return 0
    if a.run:
        for inst in [x.strip() for x in a.inst.split(",") if x.strip()]:
            run_inst(inst, wins=tuple(x.strip() for x in a.win.split(",") if x.strip()), tag=a.tag,
                     spread=(SPREAD_CENSUS.get(inst) if a.spread == -1 else a.spread), models=tuple(m for m in a.models.split(",") if m) or None)
        return 0
    if a.report:
        with io.open(CENSUS, encoding="utf-8") as f:
            census = json.load(f)
        mini_lines = None
        mp = os.path.join(CACHE, "mini.json")
        if os.path.exists(mp):
            with io.open(mp, encoding="utf-8") as f:
                mini_lines = judge_mini(json.load(f))
        R = compute([x.strip() for x in a.inst.split(",") if x.strip()])
        txt = render(R, census, now=a.now, mini_lines=mini_lines)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8") as f:
                f.write(txt)
        print(txt[:6000])
        return 0
    ap.error("one of --self-test, --mini, --run, --report")


if __name__ == "__main__":
    raise SystemExit(main())
