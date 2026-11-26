# -*- coding: utf-8 -*-
"""T-627: the TREND-FOLLOWING CONTROL ARM (TSMOM) on our own tapes - a benchmark for the grid, ZERO grid engine (01.11.2026).

WHY (operator 01.11, 'запускаем'). The grid's long-run edge is indistinguishable from zero (nine-leg portfolio 0.061 per year,
T-530.1 / T-589.1), while trend-following CTAs are quoted at Calmar 0.3-0.5 over decades - a figure from general knowledge.
Is the tenfold difference real on OUR data? The honest answer is a control arm: the simplest time-series momentum with
volatility-targeted sizing and the same broker costs, on the same 9 legs and three eras, judged by the same metric as the grid.
It is a benchmark, not a candidate: nothing goes live from it.

THE DATA. Daily bars are SAMPLED from the minute grids that scripts/t584_step_scale_audit.py builds from the ticks (Dukascopy
one-month tick files D:/Nevod_tick_cache_duka_hist for the early and mid eras, the Robo tape D:/Nevod_tick_cache for ours; a
minute's mid is its last tick, its spread the mean tick spread): one sample per calendar day of the STORED (broker server) clock,
the last grid minute at or before SAMPLE_HOUR:00 of that clock. The bars are built once per (leg, era) and cached in
logs/t627/bars_<leg>_<era>.parquet with their tick count and date span (gitignored, regenerable by --prepare).

THE ARM (accept (1)). signal = sign of the log return over a lookback L in {21, 63, 126, 252} samples (1, 3, 6, 12 months);
position = (VOL_TARGET / realized annualized vol of the last VOL_WIN daily log returns) x sign, capped at CAP x notional; the
position is rebalanced only when the sign flips or the target size moves by more than REBAL of the held size; the signal of
sample i decides the position held from sample i to sample i+1 (no look-ahead). Costs: half the sampled minute's spread per
executed side (one full spread per round trip), the Robo book's swap per night held (tick_cache/<SYM>/spec.json swap_long /
swap_short in points per lot, swap_mode 1; Wednesday counts 3 nights, Saturday and Sunday 0 - 7 per week), no slippage.
Accounting is in FRACTIONS OF THE NOTIONAL (quote-currency P&L divided by the price), scaled by NOTIONAL = 90000 (the champion's
deposit); the conversion of the quote currency to the account currency is not modelled - it cancels in income/floor to first order.

THE METRIC (accept (2)): a CYCLE is a run of one sign of the held position; its P&L (moves, swap, trade costs) floats until the
sign ends and is realized then; the money rule is the PIGGY BANK of scripts/t268_mutual_aid.withdrawal_machine (mode tp: realized
profit leaves at once, a loss stays until later profits cover it), called with capital 0 and no margin so the floor is the worst
mark of floating plus uncovered losses from the window start; income = realized cycles + the floating at the window end
(liquidation, as the grid's measure); income/floor per year = (income / years) / floor. Also Sharpe (daily net P&L, sqrt(260)),
Calmar (annual net return / max drawdown of the cumulative net path), max drawdown, trades per year (executed rebalances).

THE COMPARATOR (accept (3)): the grid champion on the SAME window. Eras early and mid: the champion config's clean-started run
of logs/t485_hist (the common-window document, else the leg's own window cut to the era) measured by scripts/t509_rank_transfer._metric
(field yearly = (income / years) / floor, income = closed cycles + terminal floating, floor = the piggy machine's least capital at the
book's stop-out, trades = closed cycles); era ours: the cell champion|ours of logs/t509/metrics_<SYM>.json (the same measure on the
champion card). PAIRED per cell, tie band TIE on the yearly ratio. The equal-weight mean of the four lookbacks' positions is the
NO-CHOICE arm; the four lookbacks stand side by side, none is selected (accept (5)); the random-sign control (accept (4)) keeps the
arm's sizes and its number of sign flips, places the flips at random, DRAWS draws per cell, and the 10/50/90 percentiles are printed.

    python -X utf8 scripts/t627_tsmom.py --self-test
    python -X utf8 scripts/t627_tsmom.py --prepare [--legs A,B] [--eras early,mid]     # bars from the ticks into logs/t627 (resumable)
    python -X utf8 scripts/t627_tsmom.py --grid                                        # the grid's cell numbers into logs/t627/grid_cells.json
    python -X utf8 scripts/t627_tsmom.py --report [--no-write]
"""
# table:ok - the rows pair two instruments (grid document, TSMOM simulation) by the yearly income/floor each one's own measure gives;
#            income and floor are printed per row (decomposition) and every row carries its trades
# rank:ok - no lookback is selected: the four stand side by side and the equal-weight arm is the no-choice arm; the 'best lookback'
#           line only SCORES prediction (7), and the lookback order between eras goes through scripts/rank_signal.py in both directions
from __future__ import annotations

import argparse
import calendar
import glob
import gzip
import hashlib
import io
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CACHE = os.path.join(ROOT, "logs", "t627")
REPORT = os.path.join(ROOT, "docs", "reports", "T627_tsmom.txt")
SPEC_DIR = os.path.join(ROOT, "tick_cache")
HIST_DIR = os.path.join(ROOT, "logs", "t485_hist")
T509 = os.path.join(ROOT, "logs", "t509", "metrics_%s.json")
GRID_CELLS = os.path.join(CACHE, "grid_cells.json")
RESULTS = os.path.join(CACHE, "results.json")
ROBO_SYMBOLS = os.path.join(ROOT, "docs", "reports", "T578_robo_symbols.json")

LEGS9 = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
ERA_ORDER = ("early", "mid", "ours")
LOOKBACKS = (("1m", 21), ("3m", 63), ("6m", 126), ("12m", 252))
ARMS = ("1m", "3m", "6m", "12m", "ew")
VOL_WIN = 60
VOL_TARGET = 0.10
CAP = 3.0
REBAL = 0.25
SAMPLE_HOUR = 22          # server (stored) clock: the last grid minute at or before 22:00
NOTIONAL = 90000.0
TIE = 0.02
DRAWS = 20
ANN = 260.0
SEED = 627
YEAR = 365.25 * 86400.0

PRED = [
    (1, 0.60, "the equal-weight TSMOM arm has income/floor per year above 0 on at least 6 of 9 legs over the FULL 2010-2026 span"),
    (2, 0.55, "its pooled all-era ratio lies between 0.10 and 0.40 (grid: 0.061) - above the grid but far from 'tenfold'"),
    (3, 0.70, "TSMOM beats the random-sign band (above its 90th percentile) on at most 4 of 9 legs on each era taken alone"),
    (4, 0.65, "on the mid era 2015-2022 TSMOM beats the grid champion paired on at least 6 of 9 legs"),
    (5, 0.70, "on our tape 2022-2026 the grid beats TSMOM paired on at least 6 of 9 legs"),
    (6, 0.60, "the max drawdown of the TSMOM portfolio over 16 years is between 15 and 35 percent of the vol-target notional and its worst month is NOT 2024-08"),
    (7, 0.60, "the 12-month lookback is the best single lookback on the pooled all-era ratio, the 1-month the worst"),
    (8, 0.55, "turnover: TSMOM trades per year per leg below 60"),
]
PRED_STAMP = "01.11.2026 12:55"
PRED_DIGEST = "47cfbf63539c72c671d01b2dddb0331c"


def prediction_text() -> str:
    return "\n".join("(%d) p=%.2f %s" % p for p in PRED)


# ============================================================================== data: ticks -> minute grid -> daily samples

def pip_of(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


def epoch_of(day: str) -> int:
    y, m, d = (int(x) for x in day.split("-"))
    return calendar.timegm((y, m, d, 0, 0, 0))


def daily_from_grid(grid: dict, hour: int = SAMPLE_HOUR):
    """One sample per calendar day of the stored clock: the last grid minute at or before hour:00. Returns (epoch seconds, mid, spread)."""
    ep, mid, spr = grid["epoch"], grid["mid"], grid["spr"]
    ok = np.flatnonzero((ep % 1440) <= hour * 60)
    if ok.size == 0:
        return np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0)
    days = ep[ok] // 1440
    last = np.append(np.flatnonzero(np.diff(days) != 0), days.size - 1)
    sel = ok[last]
    return (ep[sel] * 60).astype(np.int64), mid[sel].astype(float), spr[sel].astype(float)


def bars_path(leg: str, era: str) -> str:
    return os.path.join(CACHE, "bars_%s_%s.parquet" % (leg, era))


def build_bars(leg: str, era: str, log=print) -> dict:
    """Ticks of the cell -> minute grid (t584 helpers) -> daily samples; cached as parquet + meta json."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    import t584_step_scale_audit as T
    t0 = time.time()
    files = T.era_files(leg, era)
    lo, hi = ERAS[era]
    parts, bad = [], []
    ticks = 0
    for p in files:
        mm = T.read_minutes(p, lo, hi, bad)
        ticks += int(mm[3].sum())
        parts.append(mm)
    grid = T.to_grid(*T.merge_minutes(parts))
    ep, mid, spr = daily_from_grid(grid)
    os.makedirs(CACHE, exist_ok=True)
    pq.write_table(pa.table({"epoch": ep, "mid": mid, "spread": spr}), bars_path(leg, era))
    meta = {"leg": leg, "era": era, "files": [os.path.basename(p) for p in files], "ticks": ticks, "bad_quotes": int(sum(bad)),
            "minutes": int(grid["mid"].size), "sessions": int(len(grid["bounds"])), "days": int(ep.size),
            "span": [_day(int(ep[0])), _day(int(ep[-1]))] if ep.size else None, "sample_hour": SAMPLE_HOUR,
            "built": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t0, 1),
            "t584_md5": hashlib.md5(io.open(T.__file__, "rb").read()).hexdigest()[:12]}
    with io.open(bars_path(leg, era) + ".meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    log("[T-627] %s %s: %d files, %d ticks, %d days %s..%s, %.0f s" % (leg, era, len(files), ticks, ep.size, meta["span"][0], meta["span"][1], meta["seconds"]))
    return meta


def load_bars(leg: str, era: str):
    import pyarrow.parquet as pq
    t = pq.read_table(bars_path(leg, era))
    with io.open(bars_path(leg, era) + ".meta.json", encoding="utf-8") as f:
        meta = json.load(f)
    return t.column("epoch").to_numpy().astype(np.int64), t.column("mid").to_numpy().astype(float), t.column("spread").to_numpy().astype(float), meta


def prepare(legs=LEGS9, eras=ERA_ORDER, force: bool = False, log=print) -> int:
    n = 0
    for leg in legs:
        for era in eras:
            if not force and os.path.exists(bars_path(leg, era)) and os.path.exists(bars_path(leg, era) + ".meta.json"):
                continue
            build_bars(leg, era, log=log)
            n += 1
    return n


def _day(epoch: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(int(epoch)))


# ============================================================================== costs: the Robo book

def spec_swap(sym: str) -> dict:
    """swap_long / swap_short (points per lot per night), point, digits, the rollover-3 weekday and the snapshot date of the Robo specification."""
    p = os.path.join(SPEC_DIR, sym, "spec.json")
    if os.path.exists(p):
        with io.open(p, encoding="utf-8") as f:
            d = json.load(f)
    else:                                              # EURUSD has no spec.json in the Robo tick cache: the Robo terminal census of T-578 (read-only, 09.10)
        p = ROBO_SYMBOLS
        with io.open(p, encoding="utf-8") as f:
            c = json.load(f)
        row = [q for q in c["symbols"] if q.get("name") == sym]
        if not row:
            raise FileNotFoundError("%s: no Robo specification (tick_cache spec.json nor %s)" % (sym, ROBO_SYMBOLS))
        q = row[0]
        d = {"swap_mode": q["swap_mode"], "swap_long": q["swap_long"], "swap_short": q["swap_short"], "point": q["trade_tick_size"], "digits": q["digits"],
             "swap_rollover3days": 3, "broker": "BrokerR (T-578 census)", "fetched_at": c.get("read_at")}
    if int(d.get("swap_mode", -1)) != 1:
        raise ValueError("%s: swap_mode %r is not 1 (points): no swap model" % (sym, d.get("swap_mode")))
    return {"swap_long": float(d["swap_long"]), "swap_short": float(d["swap_short"]), "point": float(d["point"]), "digits": int(d["digits"]),
            "rollover3days": int(d.get("swap_rollover3days", 3)), "broker": d.get("broker"), "fetched_at": d.get("fetched_at"), "path": p}


def night_weights(d0: int, d1: int, triple_wd: int = 2) -> int:
    """Swap nights between stored-clock day numbers d0 and d1 (d1 > d0): each weekday night counts 1, the triple day 3, Saturday and Sunday 0."""
    n = 0
    for d in range(int(d0), int(d1)):
        wd = (d + 3) % 7                                   # 1970-01-01 was a Thursday: Monday = 0
        if wd >= 5:
            continue
        n += 3 if wd == triple_wd else 1
    return n


def nights_between(ep: np.ndarray, triple_wd: int = 2) -> np.ndarray:
    days = (np.asarray(ep, dtype=np.int64) // 86400)
    return np.array([night_weights(days[i], days[i + 1], triple_wd) for i in range(days.size - 1)], dtype=float)


# ============================================================================== the arm

def momentum_signs(mid: np.ndarray, lb: int) -> np.ndarray:
    s = np.zeros(mid.size)
    if mid.size > lb:
        s[lb:] = np.sign(np.log(mid[lb:]) - np.log(mid[:-lb]))
    return s


def vol_scale(mid: np.ndarray, win: int = VOL_WIN, target: float = VOL_TARGET, ann: float = ANN) -> np.ndarray:
    """target / annualized realized vol of the last `win` daily log returns, known at sample i (uses returns up to i); nan before."""
    sc = np.full(mid.size, np.nan)
    r = np.diff(np.log(mid))
    if r.size >= win:
        sd = np.lib.stride_tricks.sliding_window_view(r, win).std(axis=1) * math.sqrt(ann)
        with np.errstate(divide="ignore"):
            sc[win:] = np.where(sd > 0, target / np.where(sd > 0, sd, 1.0), np.nan)
    return sc


def target_position(sign: np.ndarray, scale: np.ndarray, cap: float = CAP) -> np.ndarray:
    return np.nan_to_num(np.clip(scale, 0.0, cap), nan=0.0) * sign


def held_path(target: np.ndarray, thresh: float = REBAL) -> np.ndarray:
    """The position actually held: moved to the target only when the sign flips (or the position opens/closes) or the size moves by more than thresh."""
    held = np.zeros(target.size)
    cur = 0.0
    for i in range(target.size):
        ft = float(target[i])
        if cur == 0.0:
            if ft != 0.0:
                cur = ft
        elif ft == 0.0 or (ft > 0) != (cur > 0) or abs(ft - cur) > thresh * abs(cur):
            cur = ft
        held[i] = cur
    return held


def simulate(ep: np.ndarray, mid: np.ndarray, spr: np.ndarray, held: np.ndarray, swap: dict, notional: float = NOTIONAL) -> dict:
    """Daily accounting of a held-position path in fractions of the notional; cycles = runs of one sign, realized when the sign ends."""
    n = mid.size
    nights = nights_between(ep, 2)
    ret = mid[1:] / mid[:-1] - 1.0
    prev, cyc, cyc_sign = 0.0, 0.0, 0
    hours, cycles = [], []
    daily = np.zeros(n)
    cost_sum = swap_sum = gross_sum = 0.0
    trades = flips = 0
    for i in range(n):
        f = float(held[i])
        d = f - prev
        cost = 0.0
        if d != 0.0:
            trades += 1
            cost = abs(d) * 0.5 * spr[i] / mid[i]
            cost_sum += cost
        daily[i] -= cost                                   # the WHOLE cost of the sample, before it is split between the closed and the new cycle
        sg = 0 if f == 0.0 else (1 if f > 0 else -1)
        if sg != cyc_sign:
            if cyc_sign != 0:
                close_share = (abs(prev) / abs(d)) if d != 0.0 else 0.0
                cyc -= cost * close_share
                cycles.append((int(ep[i]), cyc * notional))
                cost -= cost * close_share
                if sg != 0:
                    flips += 1
            cyc, cyc_sign = 0.0, sg
        cyc -= cost
        hours.append((int(ep[i]), cyc * notional, 0.0))
        if i < n - 1 and f != 0.0:
            g = f * ret[i]
            sw = abs(f) * (swap["swap_long"] if f > 0 else swap["swap_short"]) * swap["point"] / mid[i] * nights[i]
            gross_sum += g
            swap_sum += sw
            cyc += g + sw
            daily[i + 1] += g + sw
        prev = f
    terminal = cyc * notional if cyc_sign != 0 else 0.0
    closed = sum(p for _e, p in cycles)
    return {"hours": hours, "cycles": cycles, "daily": daily, "closed": closed, "terminal": terminal, "income": closed + terminal,
            "gross": gross_sum * notional, "swap": swap_sum * notional, "costs": -cost_sum * notional, "trades": trades, "flips": flips,
            "years": (int(ep[-1]) - int(ep[0])) / YEAR if n > 1 else 0.0}


def piggy_floor(legs: dict) -> float:
    """The worst mark of floating plus uncovered losses under the piggy machine (capital 0, no margin: a TSMOM arm has no stop-out level of its own)."""
    import t268_mutual_aid as M
    tr = []
    M.withdrawal_machine(legs, capital=0.0, mode="tp", track=tr)
    return max(0.0, -min(eq for _e, eq, _b, _c in tr)) if tr else 0.0


def money_metrics(sim: dict, floor: float = None) -> dict:
    daily = sim["daily"]
    years = sim["years"]
    if floor is None:
        floor = piggy_floor({"X": {"hours": sim["hours"], "cycles": sim["cycles"]}})
    cum = np.cumsum(daily)
    dd = float(np.max(np.maximum.accumulate(cum) - cum)) if cum.size else 0.0
    sd = float(np.std(daily)) if daily.size > 1 else 0.0
    ann_ret = float(cum[-1]) / years if years > 0 and cum.size else 0.0
    return {"income": sim["income"], "closed": sim["closed"], "terminal": sim["terminal"], "floor": floor,
            "yearly": ((sim["income"] / years) / floor) if (floor > 0 and years > 0) else None,
            "sharpe": (float(np.mean(daily)) / sd * math.sqrt(ANN)) if sd > 0 else None,
            "maxdd": dd, "calmar": (ann_ret / dd) if dd > 0 else None, "ann_ret": ann_ret,
            "trades": sim["trades"], "trades_py": (sim["trades"] / years) if years > 0 else None, "flips": sim["flips"],
            "gross": sim["gross"], "swap": sim["swap"], "costs": sim["costs"], "years": years}


def arm_targets(mid: np.ndarray) -> dict:
    sc = vol_scale(mid)
    t = {name: target_position(momentum_signs(mid, lb), sc) for name, lb in LOOKBACKS}
    t["ew"] = sum(t[name] for name, _lb in LOOKBACKS) / float(len(LOOKBACKS))
    return t


def random_signs_like(sign_seq: np.ndarray, rng) -> np.ndarray:
    """A sign sequence with the same first active sample and the same number of sign changes, the changes placed at random."""
    nz = np.flatnonzero(sign_seq != 0)
    out = np.zeros(sign_seq.size)
    if nz.size == 0:
        return out
    start = int(nz[0])
    seq = sign_seq[start:]
    k = int(np.sum(seq[1:] != seq[:-1]))
    k = min(k, seq.size - 1)
    flips = set(rng.choice(np.arange(1, seq.size), size=k, replace=False).tolist()) if k > 0 else set()
    cur = float(rng.choice([-1.0, 1.0]))
    for i in range(seq.size):
        if i in flips:
            cur = -cur
        out[start + i] = cur
    return out


def run_cell(leg: str, era: str, draws: int = DRAWS, seed: int = SEED) -> dict:
    ep, mid, spr, meta = load_bars(leg, era)
    swap = spec_swap(leg)
    targets = arm_targets(mid)
    out = {"meta": meta, "swap": swap, "spread_pips_mean": float(np.mean(spr) / pip_of(leg)), "arms": {}, "random": {}}
    rng = np.random.default_rng(seed + sum(ord(c) for c in leg) * 7 + ERA_ORDER.index(era))
    for name in ARMS:
        sim = simulate(ep, mid, spr, held_path(targets[name]), swap)
        m = money_metrics(sim)
        out["arms"][name] = {"m": m, "daily": sim["daily"].tolist(), "hours": sim["hours"], "cycles": sim["cycles"]}
        size = np.abs(targets[name])
        sg = np.sign(targets[name])
        vals, tr = [], []
        for _k in range(draws):
            rs = simulate(ep, mid, spr, held_path(size * random_signs_like(sg, rng)), swap)
            rm = money_metrics(rs)
            vals.append(rm["yearly"] if rm["yearly"] is not None else float("nan"))
            tr.append(rm["trades"])
        v = np.array([x for x in vals if x == x])
        out["random"][name] = {"p10": float(np.percentile(v, 10)) if v.size else None, "p50": float(np.percentile(v, 50)) if v.size else None,
                               "p90": float(np.percentile(v, 90)) if v.size else None, "n": int(v.size), "trades_mean": float(np.mean(tr))}
    return out


# ============================================================================== the grid's numbers on the same windows (no engine)

def grid_doc_path(leg: str, era: str):
    a, b = ERAS[era]
    p = os.path.join(HIST_DIR, "common", "%s_%s_%s.json.gz" % (leg, a, b))
    if os.path.exists(p):
        return p, "common"
    for q in sorted(glob.glob(os.path.join(HIST_DIR, "%s_*.json.gz" % leg))):
        fn = os.path.basename(q)
        if fn[7:17] <= a and fn[18:28] >= b:
            return q, "own window cut to the era"
    return None, None


def grid_cell(leg: str, era: str) -> dict:
    if era == "ours":
        with io.open(T509 % leg, encoding="utf-8") as f:
            d = json.load(f)
        keys = [k for k in d.get("cells", {}) if k.startswith("champion|ours|")]
        if not keys or d.get("v") != 2:
            return {"yearly": None, "source": "no champion|ours cell in logs/t509/metrics_%s.json" % leg}
        m = d["cells"][keys[0]]["m"]
        return {"yearly": m.get("yearly"), "income": m.get("income"), "floor": m.get("floor"), "trades": m.get("trades"),
                "source": "logs/t509/metrics_%s.json cell %s field yearly" % (leg, keys[0])}
    p, kind = grid_doc_path(leg, era)
    if p is None:
        return {"yearly": None, "source": "no history document for %s %s" % (leg, era)}
    import t509_rank_transfer as R
    with gzip.open(p, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    a, b = (epoch_of(x) for x in ERAS[era])
    m = R._metric(doc, a, b)
    return {"yearly": m["yearly"], "income": m["income"], "floor": m["floor"], "trades": m["trades"],
            "source": "%s (%s; arm %s, deposit %s) via t509_rank_transfer._metric field yearly" % (os.path.relpath(p, ROOT).replace(os.sep, "/"), kind, doc.get("arm"), doc.get("deposit"))}


def grid_cells(force: bool = False, log=print) -> dict:
    cells = {}
    if not force and os.path.exists(GRID_CELLS):
        with io.open(GRID_CELLS, encoding="utf-8") as f:
            cells = json.load(f)
    for leg in LEGS9:
        for era in ERA_ORDER:
            k = "%s|%s" % (leg, era)
            if k in cells:
                continue
            cells[k] = grid_cell(leg, era)
            log("[T-627] grid %s %s: yearly %s (%s)" % (leg, era, _f(cells[k].get("yearly")), cells[k]["source"]))
            os.makedirs(CACHE, exist_ok=True)
            with io.open(GRID_CELLS, "w", encoding="utf-8") as f:
                json.dump(cells, f, indent=1)
    return cells


# ============================================================================== pairing, pooling, predictions

def verdict(ts, gr, tie: float = TIE) -> str:
    if ts is None or gr is None:
        return "n/a"
    d = ts - gr
    return "won" if d > tie else ("lost" if d < -tie else "tied")


def count_verdicts(words) -> dict:
    words = list(words)                        # a generator would be exhausted by the first count
    return {w: sum(1 for x in words if x == w) for w in ("won", "lost", "tied", "n/a")}


def pooled(cells: dict, arm: str, legs=LEGS9, eras=ERA_ORDER) -> dict:
    """The joint piggy machine over the legs' concatenated eras: income summed, floor of the SUM of marks, years of the union of eras."""
    legs_d, income, years, dailies = {}, 0.0, 0.0, {}
    for leg in legs:
        hours, cycles = [], []
        for era in eras:
            c = cells.get("%s|%s" % (leg, era))
            if not c:
                continue
            a = c["arms"][arm]
            hours += [tuple(h) for h in a["hours"]]
            cycles += [tuple(x) for x in a["cycles"]]
            income += a["m"]["income"]
            dailies.setdefault(era, {})[leg] = (np.array([h[0] for h in a["hours"]]), np.array(a["daily"]))
        if hours:
            legs_d[leg] = {"hours": hours, "cycles": cycles}
    for era in eras:
        if any(("%s|%s" % (leg, era)) in cells for leg in legs):
            years += (epoch_of(ERAS[era][1]) - epoch_of(ERAS[era][0])) / YEAR
    floor = piggy_floor(legs_d) if legs_d else 0.0
    return {"income": income, "floor": floor, "years": years, "yearly": ((income / years) / floor) if (floor > 0 and years > 0) else None, "n_legs": len(legs_d)}


def portfolio_path(cells: dict, arm: str, legs=LEGS9, eras=ERA_ORDER):
    """Date-aligned sum of the legs' daily net P&L fractions (one notional per leg); returns (epochs, pnl fraction of the portfolio notional)."""
    acc = {}
    for leg in legs:
        for era in eras:
            c = cells.get("%s|%s" % (leg, era))
            if not c:
                continue
            a = c["arms"][arm]
            for h, v in zip(a["hours"], a["daily"]):
                day = int(h[0]) // 86400
                acc[day] = acc.get(day, 0.0) + float(v)
    days = np.array(sorted(acc), dtype=np.int64)
    pnl = np.array([acc[d] for d in days]) / float(len(legs))
    return days * 86400, pnl


def portfolio_drawdown(ep: np.ndarray, pnl: np.ndarray) -> dict:
    cum = np.cumsum(pnl)
    peak = np.maximum.accumulate(cum)
    dd = peak - cum
    i = int(np.argmax(dd)) if dd.size else 0
    months = {}
    for e, v in zip(ep, pnl):
        key = time.strftime("%Y-%m", time.gmtime(int(e)))
        months[key] = months.get(key, 0.0) + float(v)
    worst_m = min(months, key=months.get) if months else None
    return {"maxdd": float(dd[i]) if dd.size else 0.0, "at": _day(int(ep[i])) if dd.size else None, "worst_month": worst_m,
            "worst_month_pnl": months.get(worst_m) if worst_m else None, "total": float(cum[-1]) if cum.size else 0.0}


def score_predictions(res: dict) -> list:
    cells, grid = res["cells"], res["grid"]
    full = res["full"]
    rows = []
    # (1)
    pos = sum(1 for leg in LEGS9 if (full.get(leg, {}).get("ew", {}).get("yearly") or 0.0) > 0)
    rows.append((1, pos >= 6, "equal-weight full-span ratio > 0 on %d of 9 legs" % pos))
    # (2)
    pv = res["pooled"]["ew"]["yearly"]
    rows.append((2, pv is not None and 0.10 <= pv <= 0.40, "pooled all-era ratio of the equal-weight arm %s (grid reference 0.061)" % _f(pv, 3)))
    # (3)
    beats = {}
    for era in ERA_ORDER:
        beats[era] = sum(1 for leg in LEGS9 if _above_band(cells.get("%s|%s" % (leg, era)), "ew"))
    rows.append((3, all(v <= 4 for v in beats.values()), "legs above the random 90th percentile: " + ", ".join("%s %d" % (e, beats[e]) for e in ERA_ORDER)))
    # (4), (5)
    vw = {era: count_verdicts(verdict(_ts(cells, leg, era, "ew"), _gr(grid, leg, era)) for leg in LEGS9) for era in ERA_ORDER}
    rows.append((4, vw["mid"]["won"] >= 6, "mid era: TSMOM ew won %d, lost %d, tied %d of 9" % (vw["mid"]["won"], vw["mid"]["lost"], vw["mid"]["tied"])))
    rows.append((5, vw["ours"]["lost"] >= 6, "our tape: TSMOM ew lost %d, won %d, tied %d of 9 (lost = the grid beats it)" % (vw["ours"]["lost"], vw["ours"]["won"], vw["ours"]["tied"])))
    # (6)
    pd_ = res["portfolio"]["ew"]
    rows.append((6, 0.15 <= pd_["maxdd"] <= 0.35 and pd_["worst_month"] != "2024-08",
                 "portfolio max drawdown %.1f%% of the notional at %s, worst month %s (%+.2f%%)" % (100 * pd_["maxdd"], pd_["at"], pd_["worst_month"], 100 * (pd_["worst_month_pnl"] or 0.0))))
    # (7)
    pr = {name: res["pooled"][name]["yearly"] for name, _lb in LOOKBACKS}
    valid = {k: v for k, v in pr.items() if v is not None}
    best = max(valid, key=valid.get) if valid else None      # rank:ok - scoring prediction (7) only, nothing is selected by it
    worst = min(valid, key=valid.get) if valid else None
    rows.append((7, best == "12m" and worst == "1m", "pooled all-era ratio by lookback: " + ", ".join("%s %s" % (k, _f(pr[k], 3)) for k, _lb in LOOKBACKS)))
    # (8)
    tpy = [full[leg]["ew"]["trades_py"] for leg in LEGS9 if full.get(leg, {}).get("ew", {}).get("trades_py") is not None]
    rows.append((8, bool(tpy) and max(tpy) < 60, "equal-weight trades per year per leg: min %.1f, median %.1f, max %.1f" % (min(tpy), float(np.median(tpy)), max(tpy)) if tpy else "no data"))
    return rows


def _above_band(cell, arm) -> bool:
    if not cell:
        return False
    y = cell["arms"][arm]["m"]["yearly"]
    p90 = cell["random"][arm]["p90"]
    return y is not None and p90 is not None and y > p90


def _ts(cells, leg, era, arm):
    c = cells.get("%s|%s" % (leg, era))
    return c["arms"][arm]["m"]["yearly"] if c else None


def _gr(grid, leg, era):
    return (grid.get("%s|%s" % (leg, era)) or {}).get("yearly")


def _f(v, nd: int = 3, none: str = "n/a") -> str:
    if v is None or (isinstance(v, float) and v != v):
        return none
    return ("%%.%df" % nd) % v


def full_span(cells: dict) -> dict:
    """Per leg: the three eras concatenated (income summed, the joint floor of the concatenated path, years of the union)."""
    out = {}
    for leg in LEGS9:
        out[leg] = {}
        for arm in ARMS:
            p = pooled(cells, arm, legs=(leg,))
            trades = sum(cells["%s|%s" % (leg, era)]["arms"][arm]["m"]["trades"] for era in ERA_ORDER if ("%s|%s" % (leg, era)) in cells)
            p["trades"] = trades
            p["trades_py"] = (trades / p["years"]) if p["years"] > 0 else None
            out[leg][arm] = p
    return out


def lookback_order_lines(cells: dict) -> list:
    """The order of the four lookbacks by their pooled ratio of one era against another era, both directions (scripts/rank_signal.py); reference only."""
    import rank_signal as RS
    lines = []
    per = {era: [pooled(cells, name, eras=(era,))["yearly"] for name, _lb in LOOKBACKS] for era in ERA_ORDER}
    for a, b in (("early", "ours"), ("ours", "early"), ("mid", "ours"), ("ours", "mid"), ("early", "mid"), ("mid", "early")):
        xa = [v if v is not None else float("nan") for v in per[a]]
        xb = [v if v is not None else float("nan") for v in per[b]]
        if any(v != v for v in xa + xb):
            lines.append("  %s -> %s: a lookback has no ratio (floor 0) - not measured" % (a, b))
            continue
        r = RS.signal(xa, xb, name="lookbacks %s -> %s" % (a, b))
        lines.append("  %s -> %s: rho %s, drift/spread %s -> %s" % (a, b, _f(r.get("rho")), _f(r.get("ratio"), 2), r["verdict"]))
    return lines


# ============================================================================== the analysis and the report

def analyse(draws: int = DRAWS, log=print, legs=LEGS9, eras=ERA_ORDER) -> dict:
    cells = {}
    for leg in legs:
        for era in eras:
            if not os.path.exists(bars_path(leg, era)):
                log("[T-627] no bars for %s %s - skipped" % (leg, era))
                continue
            t0 = time.time()
            cells["%s|%s" % (leg, era)] = run_cell(leg, era, draws=draws)
            log("[T-627] %s %s: ew yearly %s, %.0f s" % (leg, era, _f(cells["%s|%s" % (leg, era)]["arms"]["ew"]["m"]["yearly"]), time.time() - t0))
    grid = grid_cells(log=log)
    res = {"cells": cells, "grid": grid, "full": full_span(cells), "pooled": {arm: pooled(cells, arm) for arm in ARMS},
           "pooled_era": {era: {arm: pooled(cells, arm, eras=(era,)) for arm in ARMS} for era in eras}, "portfolio": {}}
    for arm in ARMS:
        ep, pnl = portfolio_path(cells, arm)
        res["portfolio"][arm] = portfolio_drawdown(ep, pnl) if ep.size else {"maxdd": 0.0, "at": None, "worst_month": None, "worst_month_pnl": None, "total": 0.0}
    res["predictions"] = score_predictions(res)
    res["lookback_order"] = lookback_order_lines(cells)
    return res


def render(res: dict, now: str) -> str:
    import leg_or_law as L
    cells, grid = res["cells"], res["grid"]
    md5 = hashlib.md5(io.open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12]
    o = []
    o.append("T-627: TREND-FOLLOWING CONTROL ARM (TSMOM) ON OUR TAPES AND ERAS - a benchmark for the grid, zero grid engine")
    o.append("ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t627_tsmom.py --report` from the daily samples of logs/t627/bars_<leg>_<era>.parquet "
             "(built by --prepare from the ticks: Dukascopy one-month files D:/Nevod_tick_cache_duka_hist for early and mid, the Robo tape D:/Nevod_tick_cache for ours, "
             "through scripts/t584_step_scale_audit.read_minutes / to_grid), the Robo specification tick_cache/<SYM>/spec.json for the swap, the grid documents of logs/t485_hist and "
             "the cells champion|ours of logs/t509/metrics_<SYM>.json; predictions written %s BEFORE any number (docs/tasks.yaml T-627 predict_1101); script md5 %s; "
             "%d cells, %d random draws per cell and arm. Nothing goes live from this report." % (now, PRED_STAMP, md5, len(cells), DRAWS))
    o.append("")
    o.append("DEFINITIONS. Sample = the last minute at or before %d:00 of the stored (server) clock per calendar day; lookbacks 1/3/6/12 months = %s samples; vol target %.0f%% a year over %d samples (sqrt(%d)); "
             "cap %.0fx notional; rebalance on a sign flip or a size change above %.0f%%; costs = half the sampled spread per executed side + the Robo swap per night (Wed x3, Sat/Sun 0); notional %s per leg; "
             "cycle = a run of one sign; piggy bank (t268_mutual_aid.withdrawal_machine, mode tp, capital 0, no margin); floor = worst mark of floating + uncovered losses from the window start; "
             "income = realized cycles + floating at the window end; ratio = (income / years) / floor; verdict paired per cell against the grid with tie band %.2f on the ratio; "
             "random control = the arm's sizes with its number of sign flips placed at random, %d draws, percentiles 10/50/90 of the ratio."
             % (SAMPLE_HOUR, "/".join(str(lb) for _n, lb in LOOKBACKS), 100 * VOL_TARGET, VOL_WIN, int(ANN), CAP, 100 * REBAL, "%.0f" % NOTIONAL, TIE, DRAWS))
    o.append("The quote currency is not converted to the account currency (P&L in fractions of the notional): it cancels in income/floor to first order. The swap is TODAY's Robo specification in every era, "
             "exactly as the grid's history documents pay it: ГРАНИЦА КОРПУСА - the corpus holds no history of swap rates.")
    o.append("")
    o.append("DATA PER CELL (files, ticks, sampled days, span) and the COSTS used")
    o.append("%-7s %-5s %5s %12s %6s %-23s %10s %10s %10s" % ("leg", "era", "files", "ticks", "days", "span", "spread_pip", "swapL_pts", "swapS_pts"))
    for leg in LEGS9:
        for era in ERA_ORDER:
            c = cells.get("%s|%s" % (leg, era))
            if not c:
                o.append("%-7s %-5s no bars" % (leg, era))
                continue
            m, sw = c["meta"], c["swap"]
            o.append("%-7s %-5s %5d %12d %6d %-23s %10.2f %10.2f %10.2f" % (leg, era, len(m["files"]), m["ticks"], m["days"], "%s..%s" % tuple(m["span"]), c["spread_pips_mean"], sw["swap_long"], sw["swap_short"]))
    sw_src = {leg: cells.get("%s|ours" % leg, cells.get("%s|early" % leg, {})).get("swap", {}) for leg in LEGS9}
    o.append("swap source: " + "; ".join("%s %s (fetched %s)" % (leg, os.path.relpath(sw_src[leg].get("path", "?"), ROOT).replace(os.sep, "/"), sw_src[leg].get("fetched_at")) for leg in LEGS9 if sw_src[leg]))
    o.append("spread_pip = mean sampled-minute spread of the cell in pips (the tape's own spread: Dukascopy's in early/mid, Robo's in ours - the same tapes the grid documents ran on).")
    o.append("")
    for era in ERA_ORDER:
        o.append("ERA %s %s..%s - PAIRED PER LEG: the grid champion vs TSMOM (income/floor per year; ew = equal weight of the four lookbacks, the no-choice arm)" % (era, ERAS[era][0], ERAS[era][1]))
        o.append("%-7s %7s %6s | %7s %7s %7s %7s %7s | %7s %7s %7s | %-5s %6s %9s %9s" % ("leg", "grid", "trades", "1m", "3m", "6m", "12m", "ew", "rnd10", "rnd50", "rnd90", "ew-vs", "ew_tr", "ew_inc", "ew_floor"))
        words, effects = [], {}
        for leg in LEGS9:
            c = cells.get("%s|%s" % (leg, era))
            g = grid.get("%s|%s" % (leg, era)) or {}
            if not c:
                o.append("%-7s no bars" % leg)
                continue
            a = c["arms"]
            r = c["random"]["ew"]
            w = verdict(a["ew"]["m"]["yearly"], g.get("yearly"))
            words.append(w)
            if a["ew"]["m"]["yearly"] is not None and g.get("yearly") is not None:
                effects[leg] = a["ew"]["m"]["yearly"] - g["yearly"]
            o.append("%-7s %7s %6s | %7s %7s %7s %7s %7s | %7s %7s %7s | %-5s %6d %9.0f %9.0f" % (
                leg, _f(g.get("yearly")), _f(g.get("trades"), 0), _f(a["1m"]["m"]["yearly"]), _f(a["3m"]["m"]["yearly"]), _f(a["6m"]["m"]["yearly"]), _f(a["12m"]["m"]["yearly"]), _f(a["ew"]["m"]["yearly"]),
                _f(r["p10"]), _f(r["p50"]), _f(r["p90"]), w, a["ew"]["m"]["trades"], a["ew"]["m"]["income"], a["ew"]["m"]["floor"]))
        cv = count_verdicts(words)
        o.append("PAIRED ew vs grid: won %d, lost %d, tied %d (tie band %.2f); above the random 90th percentile (ew): %d of %d legs" % (
            cv["won"], cv["lost"], cv["tied"], TIE, sum(1 for leg in LEGS9 if _above_band(cells.get("%s|%s" % (leg, era)), "ew")), len(words)))
        for name, _lb in LOOKBACKS:
            cw = count_verdicts(verdict(_ts(cells, leg, era, name), _gr(grid, leg, era)) for leg in LEGS9 if ("%s|%s" % (leg, era)) in cells)
            ab = sum(1 for leg in LEGS9 if _above_band(cells.get("%s|%s" % (leg, era)), name))
            o.append("  lookback %-3s vs grid: won %d, lost %d, tied %d; above random p90: %d" % (name, cw["won"], cw["lost"], cw["tied"], ab))
        if effects:
            j = L.judge(effects, material=0.5, name="ew - grid, %s" % era)
            o.append("leg_or_law (effect = ew ratio - grid ratio, material 0.5): %s; sign %d of %d positive, p %s; top leg %s (%+.3f, share %.0f%%)" % (
                j["verdict"], j["pos"], j["n_signed"], _f(j["p_sign"]), j["top_leg"], j["top_effect"], 100 * j["share_top"]))
        pe = res["pooled_era"][era]
        o.append("pooled over the legs (REFERENCE ONLY, joint floor of the summed marks): " + ", ".join("%s %s" % (arm, _f(pe[arm]["yearly"])) for arm in ARMS))
        o.append("")
    o.append("RISK AND TURNOVER OF THE EQUAL-WEIGHT ARM PER CELL (Sharpe of daily net P&L; Calmar = annual net return / max drawdown; max DD in percent of the notional; trades per year; gross / swap / spread costs in money at the notional)")
    o.append("%-7s %-5s %7s %7s %7s %8s %6s %9s %9s %9s" % ("leg", "era", "sharpe", "calmar", "maxDD%", "trades/y", "flips", "gross", "swap", "spread"))
    for leg in LEGS9:
        for era in ERA_ORDER:
            c = cells.get("%s|%s" % (leg, era))
            if not c:
                continue
            m = c["arms"]["ew"]["m"]
            o.append("%-7s %-5s %7s %7s %7.1f %8.1f %6d %9.0f %9.0f %9.0f" % (leg, era, _f(m["sharpe"], 2), _f(m["calmar"], 2), 100 * m["maxdd"], m["trades_py"] or 0.0, m["flips"], m["gross"], m["swap"], m["costs"]))
    o.append("")
    o.append("FULL SPAN 2010-2026 PER LEG (three eras concatenated; income summed, floor of the concatenated path, years of the union = %.2f)" % res["pooled"]["ew"]["years"])
    o.append("%-7s | %7s %7s %7s %7s %7s | %8s %9s %9s" % ("leg", "1m", "3m", "6m", "12m", "ew", "ew_tr/y", "ew_inc", "ew_floor"))
    for leg in LEGS9:
        f = res["full"].get(leg) or {}
        if not f:
            continue
        o.append("%-7s | %7s %7s %7s %7s %7s | %8.1f %9.0f %9.0f" % (leg, _f(f["1m"]["yearly"]), _f(f["3m"]["yearly"]), _f(f["6m"]["yearly"]), _f(f["12m"]["yearly"]), _f(f["ew"]["yearly"]), f["ew"]["trades_py"] or 0.0, f["ew"]["income"], f["ew"]["floor"]))
    o.append("")
    o.append("POOLED ALL-ERA, NINE LEGS (REFERENCE ONLY - the unit of evidence is the leg): joint piggy floor of the summed marks, income summed, %.2f years" % res["pooled"]["ew"]["years"])
    for arm in ARMS:
        p = res["pooled"][arm]
        o.append("  %-3s: ratio %s per year (income %.0f, floor %.0f); portfolio max drawdown %.1f%% of the vol-target notional (%d x %.0f) at %s, worst month %s (%s%%)" % (
            arm, _f(p["yearly"]), p["income"], p["floor"], 100 * res["portfolio"][arm]["maxdd"], len(LEGS9), NOTIONAL, res["portfolio"][arm]["at"], res["portfolio"][arm]["worst_month"],
            _f(100 * (res["portfolio"][arm]["worst_month_pnl"] or 0.0), 2)))
    o.append("  grid reference: nine-leg portfolio +255286 over 15.9 years on the joint floor 262607 = 0.061 per year (docs/FINDINGS.md T-530.1, Dukascopy early/mid + Robo ours).")
    o.append("  the grid's cells of this report summed (reference, floors added, not joint): " + ", ".join("%s %s" % (era, _f(_grid_sum(grid, era))) for era in ERA_ORDER))
    o.append("")
    o.append("LOOKBACK ORDER BETWEEN ERAS (scripts/rank_signal.py on the four pooled ratios, both directions; 4 candidates is the instrument's minimum - reference only, no lookback is chosen)")
    o += res["lookback_order"]
    o.append("")
    o.append("GRID SOURCES PER CELL (the field used is `yearly` of the named loader)")
    for leg in LEGS9:
        for era in ERA_ORDER:
            g = grid.get("%s|%s" % (leg, era)) or {}
            o.append("  %-7s %-5s yearly %s income %s floor %s trades %s <- %s" % (leg, era, _f(g.get("yearly")), _f(g.get("income"), 0), _f(g.get("floor"), 0), _f(g.get("trades"), 0), g.get("source")))
    o.append("")
    o.append("READING THE PAIRING (stated, not hidden)")
    o.append("  * Era ours: the grid number is the champion's score on the window it was SELECTED on (in-sample, cell champion|ours); the history eras are out of sample for the champion config. "
             "TSMOM has no fitted parameter (all constants fixed in the registration before any number), so on ours the comparison is a selected champion against an unselected rule - a reference "
             "in the sense of the ranking rule of CLAUDE.md; the history eras are the fair pairing.")
    o.append("  * A steadily losing arm has a ratio near -1 / years under this metric (the floor grows with the loss): -0.2 on a 4-5 year era, -0.06 on 16 years. A negative TSMOM ratio means 'it lost money', its size says little more.")
    o.append("  * Swap snapshots: 8 legs from tick_cache/<SYM>/spec.json (Robo, 10-14.07.2026), EURUSD from the Robo terminal census docs/reports/T578_robo_symbols.json (09.10.2026) - the tick cache holds no EURUSD spec.json.")
    o.append("  * Self-test strictness: scripts/mutation_check.py, 16 of 16 strict mutants killed (mutants file logs/t627/t627_mutants.py, gitignored).")
    o.append("")
    o.append("PREDICTIONS (docs/tasks.yaml T-627 predict_1101, written %s; digest %s)" % (PRED_STAMP, hashlib.md5(prediction_text().encode("utf-8")).hexdigest()[:12]))
    hits = 0
    for num, hit, note in res["predictions"]:
        p = PRED[num - 1]
        hits += 1 if hit else 0
        o.append("  (%d) p=%.2f %s: %s - %s" % (num, p[1], "HIT " if hit else "MISS", p[2], note))
    o.append("  score: %d hits of %d" % (hits, len(res["predictions"])))
    o.append("")
    o += plain_words(res)
    return "\n".join(o) + "\n"


def _grid_sum(grid: dict, era: str):
    inc = fl = 0.0
    yrs = (epoch_of(ERAS[era][1]) - epoch_of(ERAS[era][0])) / YEAR
    for leg in LEGS9:
        g = grid.get("%s|%s" % (leg, era)) or {}
        if g.get("income") is None or g.get("floor") is None:
            return None
        inc += g["income"]
        fl += g["floor"]
    return ((inc / yrs) / fl) if fl > 0 else None


def plain_words(res: dict) -> list:
    cells, grid = res["cells"], res["grid"]
    cv = {era: count_verdicts(verdict(_ts(cells, leg, era, "ew"), _gr(grid, leg, era)) for leg in LEGS9 if ("%s|%s" % (leg, era)) in cells) for era in ERA_ORDER}
    ab = {era: sum(1 for leg in LEGS9 if _above_band(cells.get("%s|%s" % (leg, era)), "ew")) for era in ERA_ORDER}
    pe = res["pooled"]["ew"]
    pos_full = sum(1 for leg in LEGS9 if (res["full"].get(leg, {}).get("ew", {}).get("yearly") or 0.0) > 0)
    hits = sum(1 for _n, h, _t in res["predictions"] if h)
    o = ["ПРОСТЫМИ СЛОВАМИ (IN PLAIN WORDS)"]
    o.append("Вопрос оператора: правда ли на НАШИХ данных трендовая стратегия (как у CTA-фондов) в десять раз лучше сетки? Проверка: простейшая трендовая рука "
             "(знак хода цены за 1/3/6/12 месяцев, размер по волатильности, те же спреды и свопы Робо) на тех же 9 парах и трёх эпохах, судимая той же мерой, что сетка: доход в год на худший минус.")
    o.append("Ответ по эпохам (равновесная рука против чемпиона сетки, по парам): early - выиграла %d, проиграла %d, ничья %d; mid - %d / %d / %d; наша лента 2022-26 - %d / %d / %d."
             % (cv["early"]["won"], cv["early"]["lost"], cv["early"]["tied"], cv["mid"]["won"], cv["mid"]["lost"], cv["mid"]["tied"], cv["ours"]["won"], cv["ours"]["lost"], cv["ours"]["tied"]))
    o.append("Против шума (случайный знак при том же обороте): тренд выше 90-го процентиля шума на %d / %d / %d парах из 9 по эпохам early / mid / ours. На полном отрезке 2010-2026 доход/пол выше нуля у %d пар из 9."
             % (ab["early"], ab["mid"], ab["ours"], pos_full))
    o.append("Сводно по девяти парам за %.1f лет (только справка, единица доказательства - пара): равновесная трендовая рука %s в год против 0.061 у сетки (T-530.1); просадка портфеля %.1f%% от номинала, худший месяц %s."
             % (pe["years"], _f(pe["yearly"]), 100 * res["portfolio"]["ew"]["maxdd"], res["portfolio"]["ew"]["worst_month"]))
    tenfold = (pe["yearly"] is not None and pe["yearly"] >= 10 * 0.061)
    o.append("Десятикратное преимущество на наших данных %s: сводное отношение трендовой руки %s против 0.061, то есть %s. Прогнозы до счёта: попаданий %d из 8."
             % ("ПОДТВЕРЖДАЕТСЯ" if tenfold else "НЕ ПОДТВЕРЖДАЕТСЯ", _f(pe["yearly"]), ("в %.1f раза" % (pe["yearly"] / 0.061)) if (pe["yearly"] is not None and pe["yearly"] > 0) else "не выше сетки", hits))
    o.append("Это эталон, не кандидат: ничего из этого отчёта не идёт на живые счета. Цифры CTA 0.3-0.5 Calmar - из общих знаний о многорыночных фондах (фьючерсы на акции, облигации, сырьё), а здесь только валютные пары: ГРАНИЦА КОРПУСА.")
    return o


def write_results(res: dict, path: str = RESULTS) -> None:
    slim = {"grid": res["grid"], "pooled": res["pooled"], "pooled_era": res["pooled_era"], "portfolio": res["portfolio"], "predictions": res["predictions"], "full": res["full"],
            "cells": {k: {"meta": c["meta"], "swap": c["swap"], "spread_pips_mean": c["spread_pips_mean"], "arms": {a: c["arms"][a]["m"] for a in ARMS}, "random": c["random"]} for k, c in res["cells"].items()}}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump(slim, f, indent=1, default=float)


# ============================================================================== self-test (synthetic series, no data, no engine)

def _synth_grid(n_days: int = 10, start_min: int = 27567360):
    """A minute grid of n_days days with one session per day 00:00..23:59 of the stored clock, mid rising 1 pip per minute."""
    ep = np.concatenate([np.arange(start_min + d * 1440, start_min + d * 1440 + 1440) for d in range(n_days)]).astype(np.int64)
    mid = 1.0 + (ep - ep[0]) * 1e-4
    spr = np.full(ep.size, 2e-4)
    bounds = np.array([(d * 1440, (d + 1) * 1440) for d in range(n_days)], dtype=np.int64)
    return {"mid": mid, "spr": spr, "epoch": ep, "bounds": bounds}


def self_test() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)
            print("  FAIL: %s" % msg)

    # 1. the daily sample is the last minute at or before SAMPLE_HOUR:00 of each stored-clock day
    g = _synth_grid(5)
    ep, mid, spr = daily_from_grid(g)
    check(ep.size == 5 and all((e // 60) % 1440 == SAMPLE_HOUR * 60 for e in ep), "daily sample is not the %d:00 minute of each day" % SAMPLE_HOUR)
    check(abs(mid[1] - mid[0] - 1440 * 1e-4) < 1e-9, "daily mids are not one day apart on the grid")
    # 2. swap nights: Fri -> Mon is 1 night, Wed -> Thu is 3, a full week is 7
    mon = 3                                      # day number 3 = 1970-01-04 is a Sunday; (3+3)%7 = 6 -> use a Monday: day 4
    monday = 4
    check(night_weights(monday + 4, monday + 7) == 1, "Friday to Monday is not 1 night")
    check(night_weights(monday + 2, monday + 3) == 3, "Wednesday to Thursday is not 3 nights")
    check(night_weights(monday, monday + 7) == 7, "a week is not 7 nights")
    # 3. a pure up-trend: every lookback goes long after its warm-up, income > 0, the cycle count is 1, trades are few
    rng = np.random.default_rng(1)
    n = 600
    t = np.arange(n, dtype=float)
    days = (np.arange(n) // 5) * 7 + np.arange(n) % 5 + 4             # weekdays only, from a Monday
    epd = days * 86400 + SAMPLE_HOUR * 3600
    price = np.exp(0.0006 * t + 0.001 * rng.standard_normal(n).cumsum())
    swap0 = {"swap_long": 0.0, "swap_short": 0.0, "point": 1e-5}
    sprd = np.full(n, 1e-4)
    tg = arm_targets(price)
    check(np.all(tg["12m"][300:] > 0), "a pure up-trend is not long at the 12m lookback")
    held = held_path(tg["ew"])
    sim = simulate(epd, price, sprd, held, swap0)
    m = money_metrics(sim)
    check(sim["income"] > 0 and len(sim["cycles"]) == 0 and sim["terminal"] > 0, "an up-trend held to the end is not one open cycle with positive floating")
    check(m["trades"] >= 1 and (m["trades_py"] or 0) < 60, "trade count on a smooth trend is not small: %s" % m["trades"])
    # 4. mirror symmetry: the mirrored price (2 p0 - p) gives the same gross P&L at zero swap, with the signs of the positions flipped
    price_m = 2.0 * price[0] - price
    sim_m = simulate(epd, price_m, sprd, held_path(arm_targets(price_m)["12m"]), swap0)
    sim_o = simulate(epd, price, sprd, held_path(arm_targets(price)["12m"]), swap0)
    # the log-return signs mirror exactly only to first order; check the sign of the held position flips on every active sample
    h_o, h_m = held_path(arm_targets(price)["12m"]), held_path(arm_targets(price_m)["12m"])
    act = (h_o != 0) & (h_m != 0)
    check(np.all(np.sign(h_o[act]) == -np.sign(h_m[act])), "the mirrored price does not flip the held sign")
    check(sim_m["gross"] > 0 and sim_o["gross"] > 0, "the mirrored trend does not earn gross on its own side")
    # 5. the spread cost equals sum |delta f| x half spread / mid over the executed trades (one full spread per round trip)
    f = np.zeros(n)
    f[100:200] = 1.0
    s5 = simulate(epd, price, sprd, f, swap0)
    expect = -(0.5 * 1e-4 / price[100] + 0.5 * 1e-4 / price[200]) * NOTIONAL
    check(abs(s5["costs"] - expect) < 1e-9 * NOTIONAL and s5["trades"] == 2, "spread cost of one round trip is not one full spread: %.6f vs %.6f" % (s5["costs"], expect))
    # 6. the swap: one long unit over k nights pays swap_long x point / mid x nights
    swap1 = {"swap_long": -7.0, "swap_short": 2.0, "point": 1e-5}
    s6 = simulate(epd, np.full(n, 1.0), np.zeros(n), f, swap1)
    nights = nights_between(epd, 2)[100:200].sum()
    check(abs(s6["swap"] - (-7.0 * 1e-5 * nights) * NOTIONAL) < 1e-9 * NOTIONAL, "swap over the held nights is wrong")
    check(s6["income"] == s6["swap"] + s6["costs"] + s6["gross"] or abs(s6["income"] - (s6["swap"] + s6["costs"] + s6["gross"])) < 1e-6, "income is not gross + swap + costs on a flat price")
    # 7. the rebalance rule: a 20 percent size change is ignored, a 30 percent one is executed, a sign flip always
    tgt = np.array([0.0, 1.0, 1.22, 1.3, 1.3, -0.5, 0.0, 0.0])          # 22 percent is ignored, 30 percent executed, a flip always
    hp = held_path(tgt)
    check(list(hp) == [0.0, 1.0, 1.0, 1.3, 1.3, -0.5, 0.0, 0.0], "rebalance rule: %s" % list(hp))
    # 8. the random control keeps the number of sign changes and the first active sample
    sg = np.array([0.0, 0.0, 1.0, 1.0, -1.0, -1.0, 1.0, 1.0, 1.0, -1.0, 1.0, 1.0])
    k_real = int(np.sum(sg[3:] != sg[2:-1]))
    ok8 = True
    for seed8 in range(5):
        rs = random_signs_like(sg, np.random.default_rng(seed8))
        k_rand = int(np.sum(rs[3:] != rs[2:-1]))
        ok8 = ok8 and k_rand == k_real and np.all(rs[:2] == 0) and np.all(np.abs(rs[2:]) == 1.0)
    check(ok8 and k_real == 4, "random control changes the flip count or the start (real %d)" % k_real)
    # 9. the piggy floor: a cycle losing 30 then one winning 50 then one losing 10 -> floor 30 (the loss stays until covered; the second loss is covered by the surplus)
    leg = {"hours": [(0, 0.0, 0.0), (86400, -30.0, 0.0), (2 * 86400, 0.0, 0.0), (3 * 86400, 0.0, 0.0), (4 * 86400, -10.0, 0.0), (5 * 86400, 0.0, 0.0)],
           "cycles": [(2 * 86400, -30.0), (3 * 86400, 50.0), (5 * 86400, -10.0)]}
    check(abs(piggy_floor({"X": leg}) - 30.0) < 1e-9, "piggy floor is not the worst uncovered mark: %s" % piggy_floor({"X": leg}))
    leg2 = {"hours": [(0, 0.0, 0.0), (86400, -30.0, 0.0), (2 * 86400, 0.0, 0.0), (3 * 86400, -25.0, 0.0)], "cycles": [(2 * 86400, -30.0)]}
    check(abs(piggy_floor({"X": leg2}) - 55.0) < 1e-9, "a loss on the account plus a floating minus do not add up in the floor: %s" % piggy_floor({"X": leg2}))
    # 10. the ratio: income/floor per year with the tie band, and the paired words
    check(verdict(0.5, 0.49) == "tied" and verdict(0.5, 0.40) == "won" and verdict(0.3, 0.40) == "lost" and verdict(None, 0.4) == "n/a", "paired verdict words")
    cv = count_verdicts(w for w in ("won", "lost", "lost", "tied"))        # a generator must be counted fully, not only on the first pass
    check(cv == {"won": 1, "lost": 2, "tied": 1, "n/a": 0}, "count_verdicts on a generator: %s" % cv)
    mm = money_metrics({"daily": np.array([0.0, -0.01, 0.02, 0.0]), "years": 2.0, "income": 900.0, "closed": 900.0, "terminal": 0.0, "hours": [(0, 0.0, 0.0), (1, -900.0, 0.0), (2, 0.0, 0.0), (3, 0.0, 0.0)],
                        "cycles": [(2, 900.0)], "gross": 0.0, "swap": 0.0, "costs": 0.0, "trades": 2, "flips": 0})
    check(abs(mm["floor"] - 900.0) < 1e-9 and abs(mm["yearly"] - 0.5) < 1e-9 and abs(mm["maxdd"] - 0.01) < 1e-12, "ratio or drawdown: %s" % mm)
    # 11. no look-ahead: the P&L of sample i+1 uses the position decided at sample i
    f2 = np.zeros(n)
    f2[10] = 1.0
    s11 = simulate(epd, price, np.zeros(n), f2, swap0)
    check(abs(s11["daily"][11] - (price[11] / price[10] - 1.0)) < 1e-12 and s11["daily"][10] == 0.0, "the position of sample i does not earn the move i -> i+1")
    # 11b. the daily path carries every cost: its sum equals the income on a path with flips and closes
    f3 = np.zeros(n)
    f3[50:120] = 1.0
    f3[120:200] = -0.7
    f3[260:300] = 0.5
    s11b = simulate(epd, price, sprd, f3, swap1)
    check(abs(s11b["daily"].sum() * NOTIONAL - s11b["income"]) < 1e-6 and abs(s11b["income"] - (s11b["gross"] + s11b["swap"] + s11b["costs"])) < 1e-6,
          "daily path and income disagree: %.4f vs %.4f" % (s11b["daily"].sum() * NOTIONAL, s11b["income"]))
    # 12. the prediction text is frozen
    dg = hashlib.md5(prediction_text().encode("utf-8")).hexdigest()
    check(dg == PRED_DIGEST, "prediction text digest changed: %s" % dg)
    # 13. the portfolio drawdown and the worst month on a known path
    ep13 = np.array([epoch_of("2024-07-01"), epoch_of("2024-08-05"), epoch_of("2024-09-02")])
    pdd = portfolio_drawdown(ep13, np.array([0.01, -0.03, 0.02]))
    check(abs(pdd["maxdd"] - 0.03) < 1e-12 and pdd["worst_month"] == "2024-08" and pdd["at"] == "2024-08-05", "portfolio drawdown: %s" % pdd)
    print("[T-627] self-test: %s (%d checks failed)" % ("OK" if not fails else "FAIL", len(fails)))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-627 TSMOM control arm")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--prepare", action="store_true", help="build the daily bars from the ticks (cached in logs/t627)")
    ap.add_argument("--grid", action="store_true", help="the grid's cell numbers into logs/t627/grid_cells.json")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--legs", default=",".join(LEGS9))
    ap.add_argument("--eras", default=",".join(ERA_ORDER))
    ap.add_argument("--draws", type=int, default=DRAWS)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = tuple(x for x in a.legs.split(",") if x)
    eras = tuple(x for x in a.eras.split(",") if x)
    if a.prepare:
        n = prepare(legs, eras, force=a.force)
        print("[T-627] prepared %d cells" % n)
        return 0
    if a.grid:
        grid_cells(force=a.force)
        return 0
    if a.report:
        import subprocess
        res = analyse(draws=a.draws, legs=legs, eras=eras)
        try:
            now = subprocess.run(["date"], capture_output=True, text=True, timeout=10).stdout.strip() or time.strftime("%Y-%m-%d %H:%M")
        except (OSError, subprocess.SubprocessError):
            now = time.strftime("%Y-%m-%d %H:%M")
        text = render(res, now)
        if a.no_write:
            print(text)
        else:
            os.makedirs(os.path.dirname(REPORT), exist_ok=True)
            with io.open(REPORT, "w", encoding="utf-8") as f:
                f.write(text)
            write_results(res)
            print(text)
            print("[T-627] written %s and %s" % (REPORT, RESULTS))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
