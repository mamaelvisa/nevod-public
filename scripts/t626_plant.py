# -*- coding: utf-8 -*-
"""T-626: PLANTED EDGE - a real tick tape with a drift or a grid-step reversion of KNOWN size written into it, so that the selection pipeline's sensitivity can be read off the champion's numbers.

WHY. T-583.1 / T-577: nobody has measured what size of edge the pipeline (campaign -> passport -> champion_judge -> income/floor) can see at all. A planted edge of known size answers it: the champion's
config (not a new search) runs on the planted world and on the unplanted world, and the difference is read against the pad-noise floor of T-619.14 (median 137, max 2293 USD of champion income).

THE WRITER. The T-586 rules hold (memory nevod-synthetic-tape-writer-ties): every synthetic tape writes prices as ints / 10**digits (the decimal writer, never ints * point); the planting is done in INTEGER
POINTS on bid and ask alike, so the spread of every tick is preserved exactly; the tape is written into an ISOLATED cache dir under SCRATCH (never C:, never the main cache), one tape per symbol, and the
engine runs on it with cache_dir=<that dir>. Unlike T-586 the WHOLE source file is copied (not a window cut), under the SOURCE FILE'S OWN cache name, so the engine's covering lookup, its grace tail and
its H1/M1 bar lookup behave exactly as on the main cache - the unplanted world must reproduce the champion CARD to the cent, and that is the plumbing control of the mini-run (--mini).
The bars: the real H1/M1 rate files of the leg (MT5 bars, read by the adaptive ADX gate) are copied into the world with their open/high/low/close shifted by the planted offset at the bar's time, so the
gate sees the same transformation the ticks got; with a zero offset the files are copied byte for byte.

WORLDS (kind names; everything reproducible from (leg, kind, window)):
  raw0   the source parquet copied byte for byte (the raw doubles, no rewrite): THE PLUMBING CONTROL - the engine on it must equal the champion card to the cent
  n0     the decimal rewrite with a zero offset (T-586 r0): the like-for-like zero control of every planted world (a rewrite alone changes the decisions of exact ties, T-448)
  dX     DRIFT of X pips per day, X written with 'p' as the decimal point (d2 = 2 pips/day, d0p5 = 0.5, dm1 = -1): offset(t) = rint(X * pip_points * clamp((t - t_from) / 1 day, 0, D)) points,
         D = the planting window in days; the offset is 0 before date_from, grows LINEARLY with tape time (weekends included) inside [date_from, date_to) and stays FROZEN at its last value after
         date_to (no jump at the window end); added to bid and ask alike; pip_points = pip / point (10 on 5- and 3-digit symbols).
  rY     REVERSION AT THE GRID STEP of strength Y (r0p1 = 0.1): a pull of the transformed price toward the price at the last grid-step crossing. Precisely, with S = the step in points
         (default: the champion card's grid_step_base_pips_buy x pip_points; --step overrides) and v = Y * S points per hour of tape time:
           * the state is updated ON THE MINUTE CLOCK: at the first tick of every calendar minute inside [date_from, date_to); between updates the offset is constant; before date_from it is 0,
             after date_to it is frozen;
           * at the first update the anchor A = the source mid of that tick (in points) and the offset u = 0;
           * at every later update, with dt = min(hours since the previous update, 1.0) (a weekend counts as one hour), m = the source mid of the tick: (1) the PULL: g = m + u - A,
             u <- u - sign(g) * min(|g|, v * dt) (the pull never overshoots the anchor); (2) the CROSSING: g = m + u - A; if |g| >= S the anchor jumps to the level crossed,
             A <- A + sign(g) * S * floor(|g| / S) (the price at the last grid-step crossing, on the anchor's own grid), and the pull of the following minutes aims at it;
           * u is NOT reset when the anchor jumps (it carries over, so the pull alone wanders: +4235 points on EURUSD at 0.03); hence a PRE-PASS runs the same machine to the window end and the
             written offset is rint(u(t)) - rint(u_end x clamp((t - t_from) / (t_to - t_from), 0, 1)), added to bid and ask alike: the reversion is kept, its net displacement is removed
             (the offset is 0 at both ends of the window, the net move equals the source's; the linear term is u_end / D points a day, e.g. 0.28 pips/day against a pull of 1.4 pips/hour).
         In T-584's terms (net favourable move within 4 hours of a crossing) the planted reversion is at most 4 * Y * S points, e.g. Y = 0.01 on a 47-pip step = 1.9 pips in 4 hours (~2 spreads).

THE ENGINE ROUTE (the card's own): run_fixed_pass(catalog, champion, leg, deposit = the card's test deposit, "none", date_from / date_to = the card's period, save=False, require_cache=True,
cache_dir=<world>) with the defaults (grace 21 days, swap on, the adaptive schedule as the card has it) - the route whose numbers the card carries; the hourly curves are cut into the T-582 document and
scored by t531_rolling_floor.numbers through t586_null_worlds.build_document / score_document (income = closed + the floating at the end, the piggy-bank floor, trades). Records: logs/t626_plant/<LEG>_<KIND>.json.gz.

USAGE
  python -X utf8 scripts/t626_plant.py --one LEG KIND [--window A B] [--step PIPS] [--keep]      # ONE world in this process: write, run, record, delete the world dir
  python -X utf8 scripts/t626_plant.py --write LEG KIND --out DIR [--window A B]                 # write the world only (no engine), keep it
  python -X utf8 scripts/t626_plant.py --mini [--kinds raw0,n0,d2] [--report-only]               # EURUSD: raw0 (card to the cent), n0 (tie noise), d2 (2 pips/day), one process at a time, judged
  python -X utf8 scripts/t626_plant.py --plan [--write-plan]                                     # the 14-job chain plan logs/chains/T626_plant_plan.json (not launched)
  python -X utf8 scripts/t626_plant.py --self-test
"""
# table:ok - the mini report compares each world with its control on one window and names income, floor and trades in separate columns; verdict_table.py takes card metrics, not these documents
from __future__ import annotations

import argparse
import datetime as dt
import gc
import glob
import gzip
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

VERSION = 1
SCRATCH = r"<DATA>\t626_scratch"
MAIN_CACHE = os.path.join(ROOT, "tick_cache")
RECORDS = os.path.join(ROOT, "logs", "t626_plant")
REPORT_MINI = os.path.join(ROOT, "docs", "reports", "T626_plant_mini.txt")
REPORT_SCORE = os.path.join(ROOT, "docs", "reports", "T626_plant_score.txt")
PLAN_PATH = os.path.join(ROOT, "logs", "chains", "T626_plant_plan.json")
MINI_PASS = "SUMMARY: MINI PASS"

LEGS = ("EURUSD", "USDJPY")
DRIFTS = (0.1, 0.3, 1.0)                      # pips per day. Chosen AFTER the mini-run (02.11): d2 (2 pips/day = +3010 pips over the 1505-day window, the tape's own net move is +657 pips,
                                              # i.e. 4.6 times the real move) moved the champion's liquidation by -34749 USD, 15 times the max pad-noise floor (2293); the first plan (0.5, 1.5, 3)
                                              # would have measured three catastrophes. 0.1 / 0.3 / 1.0 bracket the expected threshold and still test prediction (1) (threshold between 0.5 and 3)
REVERSIONS = (0.03, 0.1, 0.3)                 # fraction of the step per hour. Re-sized AFTER the reversion mini-world (02.11): r0p03 on EURUSD (4 h x 0.03 x 470 points = 56 points = 24.6 mean
                                              # spreads of 2.29 points) moved the champion's liquidation by -770 USD, beyond the median floor (137) but INSIDE the max (2293); the first plan (0.01, 0.03,
                                              # 0.1) would have spent two worlds inside the floor. 0.03 (computed, skipped by --one) / 0.1 / 0.3 bracket the threshold from inside
MINI_LEG = "EURUSD"
MINI_KINDS = ("raw0", "n0", "d2", "r0p03")       # r0p03 added 02.11 at the coordinator's word: the mini must exercise EVERY changed path, the reversion included
NOISE_FLOOR = {"median": 137.0, "max": 2293.0}   # T-619.14: the spread of the champion's income between three negligible pads, USD
DISK_MIN_GB = 12.0

NS_SEC = 1_000_000_000
NS_MIN = 60 * NS_SEC
NS_HOUR = 3600 * NS_SEC
NS_DAY = 86_400 * NS_SEC
_KIND = re.compile(r"^(raw0|n0|d(m?)(\d+(?:p\d+)?)|r(m?)(\d+(?:p\d+)?))$")
_TAPE = re.compile(r"^([A-Z0-9]+)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]{16}\.parquet$")


def _n586():
    import t586_null_worlds as N
    return N


def _tc():
    from python_bridge import tick_cache as tc
    return tc


# ------------------------------------------------------------------------------------------------ kinds and facts

def parse_kind(kind: str):
    """'raw0' -> ('raw', 0.0); 'n0' -> ('norm', 0.0); 'd2' / 'd0p5' / 'dm1' -> ('drift', 2.0 / 0.5 / -1.0) pips per day; 'r0p1' -> ('rev', 0.1)."""
    m = _KIND.match(str(kind))
    if not m:
        raise ValueError("unknown world kind %r (raw0, n0, d<pips/day>, r<fraction of the step per hour>; 'p' is the decimal point, 'm' the minus)" % (kind,))
    if kind == "raw0":
        return "raw", 0.0
    if kind == "n0":
        return "norm", 0.0
    neg, num = (m.group(2), m.group(3)) if kind[0] == "d" else (m.group(4), m.group(5))
    x = float(num.replace("p", "."))
    return ("drift" if kind[0] == "d" else "rev"), (-x if neg else x)


def kind_name(mode: str, size: float) -> str:
    if mode == "raw":
        return "raw0"
    if mode == "norm":
        return "n0"
    s = ("%g" % abs(float(size))).replace(".", "p")
    return ("d" if mode == "drift" else "r") + ("m" if size < 0 else "") + s


def leg_facts(leg: str, main_cache: str = MAIN_CACHE) -> dict:
    """digits, point, pip and pip_points of a leg: tick_cache/<LEG>/spec.json when it exists (T-586's source), else the recorded pip size (EURUSD has no spec.json in the main cache)."""
    spec = os.path.join(main_cache, leg, "spec.json")
    if os.path.exists(spec):
        with io.open(spec, encoding="utf-8") as f:
            s = json.load(f)
        point, digits = float(s["point"]), int(s["digits"])
        pip = point * (10.0 if digits in (3, 5) else 1.0)
    else:
        pip = float(_tc().load_pip_size(leg, cache_dir=main_cache))
        digits = int(round(-math.log10(pip))) + 1
        point = float("1e-%d" % digits)
    return {"leg": leg, "digits": digits, "point": point, "pip": pip, "pip_points": int(round(pip / point)), "spec": os.path.exists(spec)}


def champion_card(leg: str):
    """(catalog, run_id, card dict) of the leg's champion through the one resolver (t485_reserve.champion_ref)."""
    cat, rid = _n586().champion_of(leg)
    paths = glob.glob(os.path.join(ROOT, "run_catalog", cat, "*_%s.json*" % rid))
    if not paths:
        raise SystemExit("REFUSED: no card of %s/%s in run_catalog" % (cat, rid))
    p = sorted(paths)[0]
    if p.endswith(".gz"):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            card = json.load(f)
    else:
        with io.open(p, encoding="utf-8") as f:
            card = json.load(f)
    return cat, rid, card


def card_reference(card: dict) -> dict:
    """The test run the mini-run must reproduce: the card's most recent python-engine test run with the largest deposit (net_profit, net_profit_liquidation, trades, period, deposit, ticks)."""
    runs = [r for r in (card.get("test_runs") or []) if r.get("engine") == "python" and r.get("period")]
    if not runs:
        raise SystemExit("REFUSED: the card has no python test run to reproduce")
    r = sorted(runs, key=lambda r_: (float(r_.get("deposit") or 0.0), str(r_.get("tested_at") or "")))[-1]
    return {"period": [str(r["period"][0])[:10], str(r["period"][1])[:10]], "deposit": float(r["deposit"]), "net_profit": r.get("net_profit"),
            "net_profit_liquidation": r.get("net_profit_liquidation"), "trades": r.get("trades"), "tick_count": r.get("_tick_count"), "tested_at": r.get("tested_at"),
            "tick_cache_sha256": r.get("tick_cache_sha256")}


def champion_step_pips(card: dict) -> float:
    cfg = card.get("config") or {}
    v = cfg.get("grid_step_base_pips_buy")
    if v is None:
        raise SystemExit("REFUSED: the card has no grid_step_base_pips_buy")
    return float(v)


def parse_day(s) -> dt.datetime:
    return dt.datetime.strptime(str(s)[:10], "%Y-%m-%d")


def utc_ns(d: dt.datetime) -> int:
    return int(d.replace(tzinfo=dt.timezone.utc).timestamp()) * NS_SEC


def source_window_of(path: str):
    m = _TAPE.match(os.path.basename(path))
    if not m:
        raise SystemExit("REFUSED: %s is not a tick-cache entry name" % path)
    return m.group(1), parse_day(m.group(2)), parse_day(m.group(3))


# ------------------------------------------------------------------------------------------------ the two plantings (integer points)

def drift_offsets(t_ns, x_pips: float, pip_points: int, t0_ns: int, t1_ns: int):
    """The drift offset in points at every time of `t_ns` (int64): rint(X * pip_points * clamp((t - t0) / day, 0, D)), 0 before t0, frozen after t1."""
    t = np.asarray(t_ns, dtype=np.int64)
    d_max = (t1_ns - t0_ns) / NS_DAY
    days = np.clip((t - t0_ns) / NS_DAY, 0.0, d_max)
    return np.rint(float(x_pips) * int(pip_points) * days).astype(np.int64)


class Reversion:
    """The grid-step reversion as a streaming state machine over time-sorted chunks (the definition is in the module docstring). apply() returns the offset in points per tick; `series` keeps
    (minute time, offset) for the bars; `jumps` counts anchor jumps; `updates` the minute updates."""

    def __init__(self, step_points: float, y_per_hour: float, t0_ns: int, t1_ns: int):
        if step_points <= 0:
            raise ValueError("the step must be positive")
        self.step, self.v = float(step_points), float(y_per_hour) * float(step_points)
        self.t0, self.t1 = int(t0_ns), int(t1_ns)
        self.u, self.anchor, self.t_prev, self.started = 0.0, None, None, False
        self.jumps, self.updates, self.last_minute = 0, 0, None
        self.series_t, self.series_u = [], []
        self.max_abs_u = 0.0
        self.overshoots, self.reached_anchor, self.max_gap = 0, 0, 0.0      # a pull that flips the sign of (mid + u - anchor) would be an overshoot: counted, must stay 0

    def _update(self, t: int, mid: float) -> None:
        if not self.started:
            self.anchor, self.u, self.t_prev, self.started = float(mid), 0.0, t, True
        else:
            dt_h = min((t - self.t_prev) / NS_HOUR, 1.0)
            g = mid + self.u - self.anchor
            self.max_gap = max(self.max_gap, abs(g))
            if g != 0.0:
                move = min(abs(g), self.v * dt_h)
                self.u -= math.copysign(move, g)
                g2 = mid + self.u - self.anchor
                if g2 * g < 0.0 and abs(g2) > 1e-9:
                    self.overshoots += 1
                if abs(g2) <= 1e-9:                                   # the pull ended ON the anchor (to float noise of a 1e5-point price)
                    self.reached_anchor += 1
            g = mid + self.u - self.anchor
            if abs(g) >= self.step:
                self.anchor += math.copysign(self.step * math.floor(abs(g) / self.step), g)
                self.jumps += 1
            self.t_prev = t
        self.updates += 1
        self.max_abs_u = max(self.max_abs_u, abs(self.u))

    def apply(self, t_ns, bid_i, ask_i):
        t = np.asarray(t_ns, dtype=np.int64)
        out = np.empty(len(t), dtype=np.int64)
        if not len(t):
            return out
        minute = t // NS_MIN
        edges = np.flatnonzero(np.diff(minute)) + 1
        starts = np.concatenate(([0], edges))
        ends = np.concatenate((edges, [len(t)]))
        for s, e in zip(starts, ends):
            ts = int(t[s])
            if ts >= self.t0 and ts < self.t1 and int(minute[s]) != self.last_minute:
                self._update(ts, (float(bid_i[s]) + float(ask_i[s])) / 2.0)
                self.last_minute = int(minute[s])
                self.series_t.append(ts)
                self.series_u.append(int(np.rint(self.u)))
            out[s:e] = int(np.rint(self.u)) if self.started else 0
        return out

    def series(self):
        return np.asarray(self.series_t, dtype=np.int64), np.asarray(self.series_u, dtype=np.int64)


def detrend_offsets(t_ns, u_end: float, t0_ns: int, t1_ns: int):
    """The linear term removed from a reversion world: rint(u_end x clamp((t - t0) / (t1 - t0), 0, 1)) points (0 at the window start, u_end from the window end on)."""
    t = np.asarray(t_ns, dtype=np.int64)
    frac = np.clip((t - t0_ns) / float(t1_ns - t0_ns), 0.0, 1.0)
    return np.rint(float(u_end) * frac).astype(np.int64)


def offsets_at(times_ns, series_t, series_u):
    """Piecewise-constant lookup: the offset of the last series time at or before each time, 0 before the first."""
    times = np.asarray(times_ns, dtype=np.int64)
    st, su = np.asarray(series_t, dtype=np.int64), np.asarray(series_u, dtype=np.int64)
    if not len(st):
        return np.zeros(len(times), dtype=np.int64)
    idx = np.searchsorted(st, times, side="right") - 1
    out = np.where(idx >= 0, su[np.clip(idx, 0, len(su) - 1)], 0)
    return out.astype(np.int64)


# ------------------------------------------------------------------------------------------------ writing a world

def _iter_source(src_path: str, batch_rows: int = 1 << 20):
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(src_path)
    for batch in pf.iter_batches(batch_size=batch_rows, columns=["time", "bid", "ask"]):
        t = batch.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64)
        if len(t):
            yield t, batch.column("bid").to_numpy(), batch.column("ask").to_numpy()


def write_planted_tape(src_path: str, out_path: str, facts: dict, mode: str, size: float, window, step_points: float = None, log=print) -> dict:
    """Stream the source parquet into `out_path`: the decimal rewrite (ints / 10**digits) with the planted offset added to bid and ask in integer points. mode 'norm' = zero offset.
    Returns the facts of the written tape (ticks, digests, first/last prices, offset stats, how many raw doubles the rewrite changed)."""
    import pyarrow.parquet as pq
    N, tt = _n586(), None
    from scripts import tape_transforms as tt
    digits, pp = facts["digits"], facts["pip_points"]
    t0, t1 = utc_ns(parse_day(window[0])), utc_ns(parse_day(window[1]))
    if t1 <= t0:
        raise SystemExit("REFUSED: empty planting window %s..%s" % (window[0], window[1]))
    rev = Reversion(step_points, size, t0, t1) if mode == "rev" else None
    u_end = 0.0
    if rev is not None:
        # PRE-PASS (02.11, after the first r0p03 engine run): the pull carries its offset over every anchor jump, so on a real tape the offset wanders (r0p03 on EURUSD ended at +4235 points =
        # +423 pips, 64 percent of the tape's own net move) and a reversion world would ALSO be a drift world. The pre-pass runs the same state machine to the window end; the written offset is
        # rint(u(t)) - rint(u_end x clamp((t - t0) / (t1 - t0), 0, 1)): the planted reversion is kept, its net displacement over the window is removed (end offset 0, the net move = the source's).
        pre = Reversion(step_points, size, t0, t1)
        for t_, b_, a_ in _iter_source(src_path):
            pre.apply(t_, N.to_ints(b_, digits), N.to_ints(a_, digits))
        u_end = float(pre.u)
        del pre
    tmp = out_path + ".tmp"
    writer = pq.ParquetWriter(tmp, tt._tick_schema())
    dig_t, dig_p = hashlib.sha1(), hashlib.sha1()
    st = {"ticks": 0, "rewritten": 0, "first": None, "last": None, "off_min": 0, "off_max": 0, "off_last": 0, "off_first_nonzero_t": None, "spread_min": None, "spread_max": None, "spread_sum": 0}
    prev_t = None
    t_start = time.time()
    try:
        for t, b, a in _iter_source(src_path):
            if (len(t) > 1 and bool((np.diff(t) < 0).any())) or (prev_t is not None and int(t[0]) < prev_t):
                raise SystemExit("REFUSED: the source %s is not time-sorted" % os.path.basename(src_path))
            prev_t = int(t[-1])
            bi, ai = N.to_ints(b, digits), N.to_ints(a, digits)
            if mode == "drift":
                off = drift_offsets(t, size, pp, t0, t1)
            elif mode == "rev":
                off = rev.apply(t, bi, ai) - detrend_offsets(t, u_end, t0, t1)
            else:
                off = np.zeros(len(t), dtype=np.int64)
            bo, ao = bi + off, ai + off
            if int(bo.min()) <= 0:
                raise SystemExit("REFUSED: the planted bid reaches <= 0 points")
            nb, na = N.from_ints(bo, digits), N.from_ints(ao, digits)
            st["rewritten"] += int(np.count_nonzero(b != N.from_ints(bi, digits))) + int(np.count_nonzero(a != N.from_ints(ai, digits)))
            tt._write_tick_batch(writer, t, nb, na)
            dig_t.update(np.ascontiguousarray(t).tobytes())
            dig_p.update(np.ascontiguousarray(bo).tobytes())
            dig_p.update(np.ascontiguousarray(ao).tobytes())
            sp = ao - bo
            st["spread_min"] = int(sp.min()) if st["spread_min"] is None else min(st["spread_min"], int(sp.min()))
            st["spread_max"] = int(sp.max()) if st["spread_max"] is None else max(st["spread_max"], int(sp.max()))
            st["spread_sum"] += int(sp.sum())
            st["off_min"], st["off_max"], st["off_last"] = min(st["off_min"], int(off.min())), max(st["off_max"], int(off.max())), int(off[-1])
            if st["off_first_nonzero_t"] is None:
                nz = np.flatnonzero(off)
                if len(nz):
                    st["off_first_nonzero_t"] = int(t[nz[0]])
            if st["first"] is None:
                st["first"] = [int(t[0]), int(bo[0]), int(ao[0])]
            st["last"] = [int(t[-1]), int(bo[-1]), int(ao[-1])]
            st["ticks"] += int(len(t))
        writer.close()
    except BaseException:
        writer.close()
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    if st["ticks"] == 0:
        os.remove(tmp)
        raise SystemExit("REFUSED: the source has no ticks")
    os.replace(tmp, out_path)
    st["spread_mean"] = st["spread_sum"] / float(st["ticks"])
    info = dict(st, time_sha=dig_t.hexdigest(), price_sha=dig_p.hexdigest(), seconds=round(time.time() - t_start, 1), mode=mode, size=float(size), window=[str(window[0])[:10], str(window[1])[:10]],
                price_writer="ints / 10**digits", digits=digits, pip_points=pp)
    if rev is not None:
        info.update({"step_points": float(step_points), "pull_points_per_hour": rev.v, "anchor_jumps": rev.jumps, "minute_updates": rev.updates, "max_abs_offset": rev.max_abs_u,
                     "overshoots": rev.overshoots, "reached_anchor": rev.reached_anchor, "max_gap_points": rev.max_gap, "detrend_end_points": u_end,
                     "pull_only_end_points": float(rev.u)})
        info["series"] = rev.series()
    log("[T-626] tape %s: %d ticks, offset %d..%d points (last %d), spread %d..%d points, rewritten doubles %d, %.0f s" % (
        os.path.basename(out_path), st["ticks"], st["off_min"], st["off_max"], st["off_last"], st["spread_min"], st["spread_max"], st["rewritten"], info["seconds"]))
    return info


def rate_files(symbol: str, main_cache: str):
    return sorted(glob.glob(os.path.join(main_cache, "%s_H1_*_rates.parquet" % symbol)) + glob.glob(os.path.join(main_cache, "%s_M1_*_rates.parquet" % symbol)))


def shift_rates(files, out_cache: str, offset_fn, point: float, digits: int, log=print) -> dict:
    """Copy the leg's rate files into the world with open/high/low/close shifted by offset_fn(bar times in ns) x point and snapped to the decimal grid; a None offset_fn copies the bytes."""
    import pandas as pd
    n_copy, n_shift, max_off, n_broken = 0, 0, 0, 0
    scale = float(10 ** int(digits))
    for src in files:
        dst = os.path.join(out_cache, os.path.basename(src))
        if offset_fn is None:
            shutil.copy2(src, dst)
            n_copy += 1
            continue
        try:
            df = pd.read_parquet(src)
        except Exception as e:                                   # a broken file of the main cache (02.11: one of 1248 EURUSD rate files has no parquet footer): the engine's
            shutil.copy2(src, dst)                               # _parquet_ok treats it as missing in every world, so it is carried byte for byte and counted, never repaired
            n_broken += 1
            log("[T-626] rates: %s is unreadable (%s), copied unchanged" % (os.path.basename(src), type(e).__name__))
            continue
        t_ns = df["time"].to_numpy().astype(np.int64)
        if len(t_ns) and int(t_ns.max()) < 10 ** 12:            # epoch seconds, as MT5 rates are stored
            t_ns = t_ns * NS_SEC
        off = offset_fn(t_ns)
        max_off = max(max_off, int(np.abs(off).max()) if len(off) else 0)
        for col in ("open", "high", "low", "close"):
            df[col] = np.rint(df[col].to_numpy(dtype=np.float64) * scale + off) / scale
        df.to_parquet(dst, index=False)
        n_shift += 1
    log("[T-626] rates: %d copied, %d shifted (max |offset| %d points), %d unreadable copied unchanged -> %s" % (n_copy, n_shift, max_off, n_broken, out_cache))
    return {"copied": n_copy, "shifted": n_shift, "max_abs_offset": max_off, "broken": n_broken}


def _copy_quality(src_path: str, out_path: str, synthetic: dict) -> None:
    q = {}
    if os.path.exists(src_path + ".quality.json"):
        with io.open(src_path + ".quality.json", encoding="utf-8") as f:
            q = json.load(f)
    q = dict(q, synthetic_transform=synthetic) if synthetic else q
    with io.open(out_path + ".quality.json", "w", encoding="utf-8") as f:
        json.dump(q, f, indent=2, ensure_ascii=False)


def world_dir(scratch: str, leg: str, kind: str) -> str:
    return os.path.join(scratch, "%s_%s" % (leg, kind))


def build_world(leg: str, kind: str, out_cache: str, window, facts: dict, src_path: str, step_pips: float = None, main_cache: str = MAIN_CACHE, rates=None, log=print) -> dict:
    """The world of (leg, kind) in `out_cache`: the tape under the source's own cache name, its quality sidecar, the pip size, the rate files (shifted by the same offset). Returns its facts."""
    mode, size = parse_kind(kind)
    tc = _tc()
    sym, d0, d1 = source_window_of(src_path)
    if sym != leg:
        raise SystemExit("REFUSED: the source %s is not a tape of %s" % (src_path, leg))
    os.makedirs(out_cache, exist_ok=True)
    out_path = tc._cache_path(leg, d0, d1, out_cache)
    t_all = time.time()
    files = rate_files(leg, main_cache) if rates is None else list(rates)
    if mode == "raw":
        shutil.copy2(src_path, out_path)
        _copy_quality(src_path, out_path, {})
        info = {"ticks": None, "mode": "raw", "size": 0.0, "copied_bytes": os.path.getsize(out_path), "src_sha256": _n586().file_sha256(src_path)[0], "window": [str(window[0])[:10], str(window[1])[:10]]}
        info["dst_sha256"] = _n586().file_sha256(out_path)[0]
        if info["dst_sha256"] != info["src_sha256"]:
            raise SystemExit("REFUSED: the raw copy differs from the source (sha256)")
        rinfo = shift_rates(files, out_cache, None, facts["point"], facts["digits"], log)
    else:
        step_points = None
        if mode == "rev":
            step_points = float(step_pips) * facts["pip_points"]
        info = write_planted_tape(src_path, out_path, facts, mode, size, window, step_points, log)
        series = info.pop("series", None)
        synthetic = {"tape_writer": "t626_plant", "price_writer": "ints / 10**digits", "t626_kind": kind, "mode": mode, "size": size, "window": info["window"],
                     "source_file": os.path.basename(src_path), "step_points": step_points}
        _copy_quality(src_path, out_path, synthetic)
        t0, t1 = utc_ns(parse_day(window[0])), utc_ns(parse_day(window[1]))
        if mode == "drift":
            fn = lambda t: drift_offsets(t, size, facts["pip_points"], t0, t1)
        elif mode == "rev":
            fn = lambda t, s=series, ue=info.get("detrend_end_points", 0.0): offsets_at(t, s[0], s[1]) - detrend_offsets(t, ue, t0, t1)
        else:
            fn = None
        rinfo = shift_rates(files, out_cache, fn, facts["point"], facts["digits"], log)
    tc.save_pip_size(leg, facts["pip"], cache_dir=out_cache)
    info.update({"file": os.path.basename(out_path), "rates": rinfo, "build_seconds": round(time.time() - t_all, 1), "source_file": os.path.basename(src_path), "source_window": [d0.strftime("%Y-%m-%d"), d1.strftime("%Y-%m-%d")],
                 "step_pips": step_pips if mode == "rev" else None})
    return info


# ------------------------------------------------------------------------------------------------ the engine route and the record

def engine_runner(req: dict) -> dict:
    """ONE engine run in THIS process on the card's own route: run_fixed_pass(..., save=False, require_cache=True, cache_dir=req['cache_dir']) with its defaults (grace 21, swap on, the card's schedule)."""
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    catalog = RunCatalog(os.path.join(ROOT, "run_catalog", req["catalog"]))
    sink: dict = {}
    t0 = time.time()
    try:
        m = run_fixed_pass(catalog, req["run_id"], req["leg"], float(req["deposit"]), "none", date_from=str(req["date_from"])[:10], date_to=str(req["date_to"])[:10], save=False,
                           require_cache=True, cache_dir=req["cache_dir"], sink=sink)
    finally:
        close = getattr(catalog, "close", None)
        if close:
            close()
    curves = sink.get("hourly_curves") or m.get("hourly_curves")
    cycles = sink.get("cycles") if isinstance(sink.get("cycles"), list) else m.get("cycles")
    return {"hourly_curves": curves, "cycles": cycles, "stop_out": sink.get("stop_out"), "tick_count": sink.get("tick_count"), "peak_memory_mb": sink.get("peak_memory_mb"),
            "seconds": round(time.time() - t0, 1), "tick_cache_sha256": sink.get("tick_cache_sha256"),
            "metrics": {k: m.get(k) for k in ("net_profit", "net_profit_liquidation", "trades", "withdrawn_profit", "open_cycle_floating") if k in m}}


def record_path(records: str, leg: str, kind: str) -> str:
    return os.path.join(records, "%s_%s.json.gz" % (leg, kind))


def read_record(path: str):
    if not os.path.exists(path):
        return None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def run_world(leg: str, kind: str, window=None, step_pips=None, scratch: str = SCRATCH, records: str = RECORDS, main_cache: str = MAIN_CACHE, runner=None, keep: bool = False,
              card_fn=None, facts=None, src_path=None, log=print, force: bool = False) -> str:
    """ONE world: write the tape into a FRESH isolated cache under SCRATCH -> the engine on the card's route -> the document and the numbers -> the record; the world dir is removed in a `finally` unless --keep.
    A world that already has a record is SKIPPED (the record is returned untouched) unless `force`: the chain plan re-names the controls the mini-run already computed."""
    N = _n586()
    rp0 = record_path(records, leg, kind)
    if not force and read_record(rp0) is not None:
        log("[T-626] %s %s: record exists, skipped (%s)" % (leg, kind, rp0))
        return rp0
    cat, rid, card = (card_fn or champion_card)(leg)
    ref = card_reference(card)
    window = tuple(window) if window else tuple(ref["period"])
    facts = facts or leg_facts(leg, main_cache)
    mode, size = parse_kind(kind)
    if mode == "rev" and step_pips is None:
        step_pips = champion_step_pips(card)
    if src_path is None:
        from scripts import tape_transforms as tt
        src_path = tt.locate_source_parquet(leg, parse_day(window[0]), parse_day(window[1]), main_cache)
    if scratch == SCRATCH:
        N.scratch_guard(scratch)
    wroot = world_dir(scratch, leg, kind)
    cache_dir = os.path.join(wroot, "tick_cache")
    N.isolated_cache_guard(cache_dir, main_cache)
    if os.path.isdir(wroot):
        N.remove_tree(wroot)
    if N.free_disk_gb(scratch if os.path.isdir(scratch) else os.path.dirname(scratch)) < DISK_MIN_GB + os.path.getsize(src_path) * 4 / 2 ** 30:
        raise SystemExit("REFUSED: not enough free space on the scratch volume for a world of %s" % leg)
    os.makedirs(cache_dir)
    t_all = time.time()
    try:
        info = build_world(leg, kind, cache_dir, window, facts, src_path, step_pips, main_cache, log=log)
        req = {"leg": leg, "kind": kind, "cache_dir": cache_dir, "catalog": cat, "run_id": rid, "deposit": ref["deposit"], "date_from": ref["period"][0], "date_to": ref["period"][1]}
        raw = (runner or engine_runner)(req)
        doc = N.build_document(leg, list(ref["period"]), (cat, rid), raw, ref["deposit"], True, {})
        nums = N.score_document(doc, {"scale": 1.0})
        rec = {"tool": "scripts/t626_plant.py", "version": VERSION, "leg": leg, "kind": kind, "mode": mode, "size": size, "window": list(window), "step_pips": step_pips, "facts": facts,
               "champion": [cat, rid], "card_reference": ref, "tape": info, "engine": {k: raw.get(k) for k in ("seconds", "peak_memory_mb", "tick_count", "stop_out", "tick_cache_sha256")},
               "metrics": raw.get("metrics"), "numbers": nums, "total_seconds": round(time.time() - t_all, 1), "made": dt.datetime.now().isoformat(timespec="seconds"), "doc": doc}
        os.makedirs(records, exist_ok=True)
        rp = record_path(records, leg, kind)
        N.write_json_gz(rp, rec)
        log("[T-626] %s %s: net_profit %s liquidation %s trades %s | income %.2f floor %.2f (engine %s s, %s ticks) -> %s" % (
            leg, kind, raw["metrics"].get("net_profit"), raw["metrics"].get("net_profit_liquidation"), raw["metrics"].get("trades"), nums["income"], nums["floor"], raw.get("seconds"), raw.get("tick_count"), rp))
        return rp
    finally:
        raw = None
        gc.collect()
        if not keep and not N.remove_tree(wroot):
            log("[T-626] WARNING: the world dir %s was NOT removed" % wroot)


# ------------------------------------------------------------------------------------------------ the mini-run and its judgement

def _world_cmd(leg: str, kind: str, extra=()):
    return [sys.executable, "-u", "-X", "utf8", os.path.join("scripts", "t626_plant.py"), "--one", leg, kind] + list(extra)


def run_mini(kinds=MINI_KINDS, leg: str = MINI_LEG, records: str = RECORDS, runner=subprocess.run, log=print, report_only: bool = False) -> int:
    """raw0, n0 and d2 of EURUSD one after another in separate processes (the heavy gate is awaited before each), then the judged report."""
    if not report_only:
        # The gate is awaited ONCE, before the first world, and never between worlds: this parent process names t626_plant in its command line, so the heavy gate already counts it as computing
        # for every other driver, and a second driver whose parent waits the same way between ITS steps waits for this parent while this parent waits for it (01.11 16:48-22:47, deadlock with the
        # T-623 mini, ended by hand). Holding the machine for the whole mini (one world at a time) is the lawful reading of "one heavy process at a time".
        import heavy_gate as HG
        if any(not read_record(record_path(records, leg, k)) for k in kinds):
            HG.wait_until_free("T626_mini", log=log)
        for kind in kinds:
            if read_record(record_path(records, leg, kind)):
                log("[T-626] %s %s: record exists, kept" % (leg, kind))
                continue
            log("[T-626] mini: %s %s ..." % (leg, kind))
            r = runner(_world_cmd(leg, kind), cwd=ROOT)
            if r.returncode != 0:
                log("[T-626] mini: %s %s FAILED with code %s" % (leg, kind, r.returncode))
                return int(r.returncode) or 1
    text = mini_report(leg, kinds, records)
    os.makedirs(os.path.dirname(REPORT_MINI), exist_ok=True)
    with io.open(REPORT_MINI, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    log(text)
    return 0 if MINI_PASS in text else 1


def _cents(a, b) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) < 0.005


def judge_mini(recs: dict, floor: dict = NOISE_FLOOR) -> list:
    """The checks of the mini-run, each (name, ok, text). recs: kind -> record (None when missing)."""
    out = []
    raw0, n0 = recs.get("raw0"), recs.get("n0")
    planted = [(k, r) for k, r in recs.items() if k not in ("raw0", "n0") and r]
    if raw0:
        ref, m = raw0["card_reference"], raw0["metrics"]
        ok = _cents(m.get("net_profit"), ref["net_profit"]) and _cents(m.get("net_profit_liquidation"), ref["net_profit_liquidation"]) and int(m.get("trades") or -1) == int(ref["trades"] or -2)
        out.append(("raw0 = card", ok, "raw0 (the byte copy): net_profit %s vs card %s, liquidation %s vs %s, trades %s vs %s, ticks %s vs %s" % (
            m.get("net_profit"), ref["net_profit"], m.get("net_profit_liquidation"), ref["net_profit_liquidation"], m.get("trades"), ref["trades"], raw0["engine"].get("tick_count"), ref.get("tick_count"))))
    else:
        out.append(("raw0 = card", False, "raw0: no record"))
    control = n0 or raw0
    if n0 and raw0:
        d = float(n0["metrics"]["net_profit_liquidation"]) - float(raw0["metrics"]["net_profit_liquidation"])
        out.append(("n0 tie noise (reference)", True, "n0 (the decimal rewrite, zero offset) against raw0: liquidation %+.2f USD, trades %s vs %s, rewritten doubles %s of %s x 2" % (
            d, n0["metrics"]["trades"], raw0["metrics"]["trades"], n0["tape"].get("rewritten"), n0["tape"].get("ticks"))))
    for kind, r in planted:
        if not control:
            out.append(("%s beyond the floor" % kind, False, "%s: no control" % kind))
            continue
        cname = "n0" if control is n0 else "raw0"
        d = float(r["metrics"]["net_profit_liquidation"]) - float(control["metrics"]["net_profit_liquidation"])
        df = float(r["numbers"]["floor"]) - float(control["numbers"]["floor"])
        ok = abs(d) > floor["max"]
        if r.get("mode") == "rev":
            # a MEASUREMENT, not a gate: whether a reversion of this size moves the champion beyond the floor is what the curve asks; the gate of the mini is the plumbing and the fired path
            out.append(("%s vs the floor (measured)" % kind, True, "%s against %s: liquidation %+.2f USD (%s -> %s; floor of T-619.14 median %g, max %g: %s), piggy floor %+.2f (%s -> %s), trades %s -> %s" % (
                kind, cname, d, control["metrics"]["net_profit_liquidation"], r["metrics"]["net_profit_liquidation"], floor["median"], floor["max"], "BEYOND the max" if ok else ("beyond the median only" if abs(d) > floor["median"] else "INSIDE"),
                df, control["numbers"]["floor"], r["numbers"]["floor"], control["metrics"]["trades"], r["metrics"]["trades"])))
        else:
            out.append(("%s beyond the floor" % kind, ok, "%s against %s: liquidation %+.2f USD (%s -> %s; floor of T-619.14 median %g, max %g: %s), piggy floor %+.2f (%s -> %s), trades %s -> %s" % (
            kind, cname, d, control["metrics"]["net_profit_liquidation"], r["metrics"]["net_profit_liquidation"], floor["median"], floor["max"], "BEYOND the max" if ok else ("beyond the median only" if abs(d) > floor["median"] else "INSIDE"),
            df, control["numbers"]["floor"], r["numbers"]["floor"], control["metrics"]["trades"], r["metrics"]["trades"])))
        tp, tc_ = r["tape"], control["tape"]
        if r.get("mode") == "rev":
            fired = (tp.get("price_sha") != tc_.get("price_sha") and int(tp.get("anchor_jumps") or 0) > 0 and float(tp.get("max_abs_offset") or 0) > 0 and tp.get("overshoots") == 0
                     and int(tp.get("off_last") or 0) == 0 and tp.get("detrend_end_points") is not None)
            out.append(("%s path fired" % kind, fired, "%s: the reversion path fired - %s anchor jumps (crossings of a %g-point step), %s minute updates, max |offset of the pull alone| %.1f points, written offset range %s..%s, "
                        "the pull reached the anchor in %s updates and OVERSHOT it in %s (must be 0), largest gap to the anchor before a pull %.1f points; the pull alone ended at %s points, removed by the detrend: "
                        "written offset at the tape end %s (must be 0); price digest differs: %s" % (
                            kind, tp.get("anchor_jumps"), float(tp.get("step_points") or 0), tp.get("minute_updates"), float(tp.get("max_abs_offset") or 0), tp.get("off_min"), tp.get("off_max"),
                            tp.get("reached_anchor"), tp.get("overshoots"), float(tp.get("max_gap_points") or 0),
                            "n/a" if tp.get("pull_only_end_points") is None else "%+.1f" % float(tp["pull_only_end_points"]), tp.get("off_last"), tp.get("price_sha") != tc_.get("price_sha"))))
            continue
        fired = tp.get("price_sha") != tc_.get("price_sha") and int(tp.get("off_last") or 0) != 0
        out.append(("%s path fired" % kind, fired, "%s: the planted path fired - offset %s..%s points, last %s (expected for %s: %s), last bid %s vs control %s, price digest differs: %s" % (
            kind, tp.get("off_min"), tp.get("off_max"), tp.get("off_last"), kind, _expected_last_offset(r), (tp.get("last") or [None, None])[1], (tc_.get("last") or [None, None])[1] if tc_.get("last") else "(raw copy)",
            tp.get("price_sha") != tc_.get("price_sha"))))
    return out


def _expected_last_offset(rec: dict):
    if rec.get("mode") != "drift":
        return "n/a"
    w = rec["window"]
    days = (parse_day(w[1]) - parse_day(w[0])).days
    return int(round(float(rec["size"]) * int(rec["facts"]["pip_points"]) * days))


def mini_report(leg: str, kinds, records: str) -> str:
    recs = {k: read_record(record_path(records, leg, k)) for k in kinds}
    checks = judge_mini(recs)
    when = time.strftime("%d.%m.%Y %H:%M")
    lines = ["T-626: THE JUDGED MINI-RUN OF THE PLANTING INSTRUMENT (%s; worlds %s; one engine process at a time on the card's own route)" % (leg, ", ".join(kinds)),
             "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t626_plant.py --mini` from the records logs/t626_plant/%s_{%s}.json.gz; script md5 %s; the champion %s; "
             "the card's reference run: period %s, deposit %s; predictions: docs/tasks.yaml T-626 predict_1101 (written 01.11.2026 12:40 BEFORE any run, not scored here - the mini-run is a plumbing check, not the design)." % (
                 when, leg, ",".join(kinds), _script_md5(), _champ_text(recs), _ref_text(recs, "period"), _ref_text(recs, "deposit")),
             "", "DEFINITIONS (the module docstring of scripts/t626_plant.py is the source):",
             "  dX   drift of X pips per day: offset(t) = rint(X x pip_points x clamp((t - t_from)/day, 0, D)) points, linear in tape time, 0 before date_from, frozen after date_to; added to bid and ask alike (spread preserved).",
             "  rY   reversion at the grid step of strength Y: on the minute clock, the offset is pulled toward the anchor at Y x S points per hour (never overshooting), and the anchor jumps to the grid level crossed",
             "       whenever the transformed mid is >= S from it (S = the champion's grid_step_base_pips_buy in points); exercised by r0p03 (added 02.11).",
             "  raw0 the byte copy of the real tape (plumbing control); n0 the decimal rewrite with a zero offset (T-586 r0: the zero control of the planted worlds).", "", "CHECKS:"]
    for name, ok, text in checks:
        lines.append("  %-28s %s  %s" % (name, "PASS" if ok else "FAIL", text))
    lines.append("")
    lines.append("WORLDS (income = closed + the floating at the end, the piggy-bank floor, trades; the card's route, deposit %s):" % _ref_text(recs, "deposit"))
    lines.append("  %-6s %12s %12s %12s %12s %7s %10s %9s" % ("kind", "net_profit", "liquidation", "income", "floor", "trades", "ticks", "engine s"))
    for k in kinds:
        r = recs.get(k)
        if not r:
            lines.append("  %-6s (no record)" % k)
            continue
        m, n, e = r["metrics"], r["numbers"], r["engine"]
        lines.append("  %-6s %12s %12s %12.2f %12.2f %7s %10s %9s" % (k, m.get("net_profit"), m.get("net_profit_liquidation"), n["income"], n["floor"], m.get("trades"), e.get("tick_count"), e.get("seconds")))
    lines += [""] + scale_lines(recs) + superseded_lines(leg, records, recs.get("n0"))
    n_ok = sum(1 for _n, ok, _t in checks if ok)
    lines.append("")
    lines.append("%s (%d of %d checks)" % (MINI_PASS if n_ok == len(checks) else "SUMMARY: MINI FAIL", n_ok, len(checks)))
    lines.append("CAVEATS: (1) ГРАНИЦА КОРПУСА - one leg, one window, one drift size: the mini-run proves the plumbing and that the planted path moves the engine's numbers, nothing about the threshold; "
                 "(2) one reversion size only (0.03 of the step per hour); the curve is the chain plan's (DEBT, owner T-626).")
    return "\n".join(lines) + "\n"


def superseded_lines(leg: str, records: str, ctl) -> list:
    """The reversion records written BEFORE the drift-neutral definition (kept aside as <LEG>_<KIND>_nodetrend_<HHMM>.json.gz): what the pull alone did, so the change of definition is evidence, not a rewrite."""
    out = []
    for p in sorted(glob.glob(os.path.join(records, "%s_*_nodetrend_*.json.gz" % leg))):
        r = read_record(p)
        if not r or not ctl:
            continue
        tp = r["tape"]
        d = float(r["metrics"]["net_profit_liquidation"]) - float(ctl["metrics"]["net_profit_liquidation"])
        if not out:
            out.append("SUPERSEDED (the first reversion run, before the detrend; kept as evidence):")
        out.append("  %s (%s): the pull alone, offset carried over %s anchor jumps, ended at %s points = %+.1f pips (the tape's own net move %+.1f pips): a reversion world that was ALSO a drift world; "
                   "liquidation %s vs n0 %s (%+.2f), piggy floor %s, trades %s -> definition changed to the drift-neutral offset (end offset 0)" % (
                       os.path.basename(p), r["kind"], tp.get("anchor_jumps"), tp.get("off_last"), float(tp.get("off_last") or 0) / float(r["facts"]["pip_points"]),
                       (int(ctl["tape"]["last"][1]) - int(ctl["tape"]["first"][1])) / float(ctl["facts"]["pip_points"]), r["metrics"]["net_profit_liquidation"],
                       ctl["metrics"]["net_profit_liquidation"], d, round(float(r["numbers"]["floor"]), 2), r["metrics"]["trades"]))
    return out + ([""] if out else [])


def scale_lines(recs: dict) -> list:
    """JUDGEMENT OF SCALE: the cumulative planted move of every drift world against the control tape's own net move over the window (first and last bid of the n0 tape, integer points)."""
    ctl = recs.get("n0")
    out = ["SCALE (what the planted drift means against the tape itself):"]
    if not ctl or not ctl["tape"].get("first"):
        return out + ["  (no n0 record)"]
    pp = int(ctl["facts"]["pip_points"])
    net = (int(ctl["tape"]["last"][1]) - int(ctl["tape"]["first"][1])) / pp
    w = ctl["window"]
    days = (parse_day(w[1]) - parse_day(w[0])).days
    out.append("  the control tape (whole file, %s..%s with the grace tail): first bid %d, last bid %d points: net move %+.1f pips; the planting window %s..%s is %d days" % (
        ctl["tape"].get("source_window", ["?", "?"])[0], ctl["tape"].get("source_window", ["?", "?"])[1], ctl["tape"]["first"][1], ctl["tape"]["last"][1], net, w[0], w[1], days))
    for k, r in recs.items():
        if r and r.get("mode") == "drift":
            cum = float(r["size"]) * days
            d = float(r["metrics"]["net_profit_liquidation"]) - float(ctl["metrics"]["net_profit_liquidation"])
            out.append("  %s: %g pips/day x %d days = %+.0f pips planted (%.2f times the tape's own |net move|); liquidation %+.0f USD = %.1f times the max pad-noise floor (%g)" % (
                k, float(r["size"]), days, cum, abs(cum) / max(abs(net), 1e-9), d, abs(d) / NOISE_FLOOR["max"], NOISE_FLOOR["max"]))
            out.append("  -> 2 pips/day is far beyond any plausible threshold; the full design plants %s pips/day (DRIFTS, chosen after this mini-run) so the curve brackets the threshold instead of measuring catastrophes" % (
                ", ".join("%g" % x for x in DRIFTS)))
    return out


def _script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def _champ_text(recs: dict) -> str:
    for r in recs.values():
        if r:
            return "%s/%s" % tuple(r["champion"])
    return "n/a"


def _ref_text(recs: dict, key: str):
    for r in recs.values():
        if r:
            v = r["card_reference"].get(key)
            return "%s..%s" % tuple(v) if isinstance(v, list) else v
    return "n/a"


# ------------------------------------------------------------------------------------------------ the scorer: the sensitivity curve per leg
# leg:ok - every row and every verdict of the scorer is ONE leg against its OWN unplanted control; no number is pooled across legs, and a prediction "on both legs" is the conjunction of two per-leg words

REAL_REVERSION_POINTS = -1.11      # T-584.1: the median net favourable move within 4 hours after three grid steps, points (negative = no reversion), 27 cells


def load_records(records: str = RECORDS) -> dict:
    """{(leg, kind): record} of every world record except the plumbing control raw0."""
    out = {}
    for p in sorted(glob.glob(os.path.join(records, "*_*.json.gz"))):
        m = re.match(r"^([A-Z0-9]+)_([a-z0-9]+)\.json\.gz$", os.path.basename(p))
        if not m or m.group(2) == "raw0":
            continue
        try:
            parse_kind(m.group(2))
        except ValueError:
            continue
        out[(m.group(1), m.group(2))] = read_record(p)
    return out


def _ratio(rec: dict):
    n = rec["numbers"]
    return float(n["income"]) / float(n["floor"]) if float(n["floor"]) > 0 else None


def leg_spread_points(recs: dict, leg: str):
    """The mean spread of the leg's tape in points (every planted tape keeps the spread, so any record that carries it will do), else None."""
    for (lg, _k), r in sorted(recs.items()):
        if lg == leg and r and r.get("tape", {}).get("spread_mean") is not None:
            return float(r["tape"]["spread_mean"])
    return None


def real_drift_pips_per_day(ctl: dict):
    """The tape's own net move per day: (last bid - first bid) of the n0 tape in pips over the days of the source file's window."""
    tp = ctl["tape"]
    if not tp.get("first") or not tp.get("source_window"):
        return None
    days = (parse_day(tp["source_window"][1]) - parse_day(tp["source_window"][0])).days
    return (int(tp["last"][1]) - int(tp["first"][1])) / float(ctl["facts"]["pip_points"]) / max(days, 1)


def curve(recs: dict, leg: str, floor: dict = NOISE_FLOOR) -> dict:
    """The leg's rows against its own n0: {control, rows: [{kind, mode, size, liq, d_liq, income, floor, ratio, d_ratio, err_ratio, trades, beyond, spreads}], smallest: {drift, rev}, spread, real_drift}."""
    ctl = recs.get((leg, "n0"))
    if not ctl:
        return {"leg": leg, "control": None, "rows": [], "smallest": {"drift": None, "rev": None}, "spread": None, "real_drift": None}
    liq0, r0 = float(ctl["metrics"]["net_profit_liquidation"]), _ratio(ctl)
    err = floor["max"] / float(ctl["numbers"]["floor"]) if float(ctl["numbers"]["floor"]) > 0 else None
    spread = leg_spread_points(recs, leg)
    rows = []
    for (lg, kind), r in recs.items():
        if lg != leg or kind == "n0" or not r:
            continue
        mode, size = parse_kind(kind)
        liq, ratio = float(r["metrics"]["net_profit_liquidation"]), _ratio(r)
        spreads = None
        if mode == "rev" and spread:
            spreads = 4.0 * float(size) * float(r["tape"].get("step_points") or 0.0) / spread
        rows.append({"kind": kind, "mode": mode, "size": float(size), "liq": liq, "d_liq": liq - liq0, "income": float(r["numbers"]["income"]), "floor": float(r["numbers"]["floor"]),
                     "ratio": ratio, "d_ratio": (None if ratio is None or r0 is None else ratio - r0), "err_ratio": err, "trades": r["metrics"].get("trades"),
                     "beyond": abs(liq - liq0) > floor["max"], "beyond_median": abs(liq - liq0) > floor["median"], "spreads": spreads})
    rows.sort(key=lambda x: (x["mode"], abs(x["size"])))
    smallest = {}
    for mode in ("drift", "rev"):
        hit = [abs(x["size"]) for x in rows if x["mode"] == mode and x["beyond"]]
        smallest[mode] = min(hit) if hit else None
    return {"leg": leg, "control": {"liq": liq0, "ratio": r0, "floor": float(ctl["numbers"]["floor"]), "trades": ctl["metrics"].get("trades")}, "rows": rows, "smallest": smallest,
            "spread": spread, "real_drift": real_drift_pips_per_day(ctl)}


def _row(c: dict, mode: str, size: float):
    for x in c["rows"]:
        if x["mode"] == mode and abs(x["size"] - size) < 1e-12:
            return x
    return None


def _both(words: list) -> str:
    if "MISS" in words:
        return "MISS"
    if "OPEN" in words:
        return "OPEN"
    return "HIT"


def score_predictions(curves: list, drifts=DRIFTS) -> list:
    """predict_1101 (1)-(5) of docs/tasks.yaml T-626, each (id, word, text); word HIT / MISS / OPEN (the worlds that decide it are not computed). 'On both legs' = the conjunction of the per-leg words."""
    full = [c for c in curves if c["control"]]
    if len(full) < 2:
        return [(i, "OPEN", "needs both legs' n0 controls (%d of 2 present)" % len(full)) for i in ("(1)", "(2)", "(3)", "(4)", "(5)")]
    out = []
    # (1) the smallest detectable drift lies in [0.5, 3] pips/day on both legs; undecided while no drift world is beyond the floor and the largest planted is below 3
    words, txt = [], []
    for c in full:
        sizes = sorted(abs(x["size"]) for x in c["rows"] if x["mode"] == "drift")
        s = c["smallest"]["drift"]
        if s is None:
            w = "MISS" if sizes and max(sizes) >= 3.0 else "OPEN"
        else:
            w = "HIT" if 0.5 <= s <= 3.0 else "MISS"
        words.append(w)
        txt.append("%s smallest drift beyond the floor %s (sizes %s)" % (c["leg"], "none" if s is None else "%g" % s, ", ".join("%g" % z for z in sizes) or "none"))
    out.append(("(1)", _both(words), "; ".join(txt) + "; bar: the smallest detected X in [0.5, 3]"))
    # (2) the smallest reversion beyond the floor is at least 2 spreads (4 x Y x step / mean spread)
    words, txt = [], []
    for c in full:
        revs = [x for x in c["rows"] if x["mode"] == "rev" and x["spreads"] is not None]
        det = [x for x in revs if x["beyond"]]
        if not revs:
            words.append("OPEN")
            txt.append("%s no reversion rows (or no spread)" % c["leg"])
            continue
        small = min(det, key=lambda x: x["size"]) if det else None
        if small:
            w = "HIT" if small["spreads"] >= 2.0 else "MISS"
        else:
            w = "HIT" if any(x["spreads"] >= 2.0 for x in revs) else "OPEN"
        words.append(w)
        txt.append("%s smallest reversion beyond the floor %s" % (c["leg"], "none" if not small else "Y=%g = %.2f spreads in 4 h" % (small["size"], small["spreads"])))
    out.append(("(2)", _both(words), "; ".join(txt) + "; bar: >= 2 spreads"))
    # (3) the tape's own drift lies ABOVE the detectable threshold (and the real reversion, T-584.1 -1.11 points, below any planted one)
    words, txt = [], []
    for c in full:
        s, rd = c["smallest"]["drift"], c["real_drift"]
        if rd is None or s is None:
            words.append("OPEN")
            txt.append("%s real drift %s, threshold %s" % (c["leg"], "n/a" if rd is None else "%+.3f" % rd, "none" if s is None else "%g" % s))
            continue
        words.append("HIT" if abs(rd) >= s else "MISS")
        txt.append("%s |real drift| %.3f pips/day %s the threshold %g" % (c["leg"], abs(rd), ">=" if abs(rd) >= s else "<", s))
    out.append(("(3)", _both(words), "; ".join(txt) + "; the real reversion %g points is negative, below every planted one" % REAL_REVERSION_POINTS))
    # (4) the response to the planted drift is strictly monotone at the 3 sizes on both legs
    words, txt = [], []
    for c in full:
        rows = [_row(c, "drift", x) for x in drifts]
        if any(r is None for r in rows):
            words.append("OPEN")
            txt.append("%s missing drift sizes" % c["leg"])
            continue
        d = [r["d_liq"] for r in rows]
        mono = all(d[i] < d[i + 1] for i in range(len(d) - 1)) or all(d[i] > d[i + 1] for i in range(len(d) - 1))
        words.append("HIT" if mono else "MISS")
        txt.append("%s d liquidation at %s = %s" % (c["leg"], "/".join("%g" % x for x in drifts), " / ".join("%+.0f" % v for v in d)))
    out.append(("(4)", _both(words), "; ".join(txt)))
    # (5) the reversion nearest 2 spreads changes the ratio by less than the drift of 1 pip/day
    words, txt = [], []
    for c in full:
        d1 = _row(c, "drift", 1.0)
        revs = [x for x in c["rows"] if x["mode"] == "rev" and x["spreads"] is not None and x["d_ratio"] is not None]
        if d1 is None or d1["d_ratio"] is None or not revs:
            words.append("OPEN")
            txt.append("%s missing d1 or reversion rows" % c["leg"])
            continue
        rv = min(revs, key=lambda x: abs(x["spreads"] - 2.0))
        words.append("HIT" if rv["d_ratio"] < d1["d_ratio"] else "MISS")
        txt.append("%s d ratio: %s (%.2f spreads) %+.3f vs d1 %+.3f" % (c["leg"], rv["kind"], rv["spreads"], rv["d_ratio"], d1["d_ratio"]))
    out.append(("(5)", _both(words), "; ".join(txt)))
    return out


def score_report(recs: dict, legs=LEGS, floor: dict = NOISE_FLOOR) -> str:
    curves = [curve(recs, leg, floor) for leg in legs]
    lines = ["T-626: THE SENSITIVITY CURVE OF THE CHAMPION TO A PLANTED EDGE (per leg, each world against its OWN unplanted control n0)",
             "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t626_plant.py --score` from logs/t626_plant/<LEG>_<KIND>.json.gz (%d records); script md5 %s; the noise floor is T-619.14 "
             "(median %g, max %g USD of champion income); predictions: docs/tasks.yaml T-626 predict_1101, written 01.11.2026 12:40 BEFORE any run." % (
                 time.strftime("%d.%m.%Y %H:%M"), len(recs), _script_md5(), floor["median"], floor["max"]),
             "", "READING: beyond = |d liquidation| > the max floor %g; the error bar of the ratio is %g / the control's piggy floor (the denominator held); "
             "a reversion's size in spreads = 4 h x Y x step / the tape's mean spread." % (floor["max"], floor["max"]), ""]
    for c in curves:
        lines.append("LEG %s" % c["leg"])
        if not c["control"]:
            lines += ["  (no n0 control: nothing to score)", ""]
            continue
        k = c["control"]
        lines.append("  control n0: liquidation %.2f, ratio income/floor %s, piggy floor %.2f, trades %s; mean spread %s points; the tape's own drift %s pips/day" % (
            k["liq"], "n/a" if k["ratio"] is None else "%.3f" % k["ratio"], k["floor"], k["trades"], "n/a" if c["spread"] is None else "%.2f" % c["spread"],
            "n/a" if c["real_drift"] is None else "%+.3f" % c["real_drift"]))
        lines.append("  %-7s %-6s %8s %12s %12s %10s %9s %9s %7s %7s  %s" % ("kind", "mode", "size", "liquidation", "d liq", "floor", "ratio", "d ratio", "+-err", "trades", "vs the floor"))
        for x in c["rows"]:
            lines.append("  %-7s %-6s %8g %12.2f %+12.2f %10.2f %9s %9s %7s %7s  %s%s" % (
                x["kind"], x["mode"], x["size"], x["liq"], x["d_liq"], x["floor"], "n/a" if x["ratio"] is None else "%.3f" % x["ratio"],
                "n/a" if x["d_ratio"] is None else "%+.3f" % x["d_ratio"], "n/a" if x["err_ratio"] is None else "%.3f" % x["err_ratio"], x["trades"],
                "BEYOND" if x["beyond"] else ("median only" if x["beyond_median"] else "inside"), "" if x["spreads"] is None else "  (%.2f spreads in 4 h)" % x["spreads"]))
        sm = c["smallest"]
        lines.append("  SMALLEST BEYOND THE FLOOR: drift %s pips/day, reversion %s of the step per hour" % (
            "none measured" if sm["drift"] is None else "%g" % sm["drift"], "none measured" if sm["rev"] is None else "%g" % sm["rev"]))
        lines.append("")
    lines.append("PREDICTIONS predict_1101 (scored at their bars; OPEN = the worlds that decide it are not computed yet):")
    for pid, word, text in score_predictions(curves):
        lines.append("  %s %-4s %s" % (pid, word, text))
    lines += ["", "CAVEATS: (1) ГРАНИЦА КОРПУСА - one champion per leg, one window (2022-06..2026-07), one tape per leg: the curve is the sensitivity of THIS config on THIS path, not of the pipeline's search;",
              "(2) the noise floor is borrowed from T-619.14 (three negligible pads on other legs and eras): a path-noise floor of these two legs on this window is a DEBT, owner T-626; (3) only a positive drift is planted (DEBT, owner T-626)."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------------ the chain plan (14 jobs, not launched)

def world_list(legs=LEGS, drifts=DRIFTS, reversions=REVERSIONS) -> list:
    out = []
    for leg in legs:
        out.append((leg, "n0"))
        out.extend((leg, kind_name("drift", x)) for x in drifts)
        out.extend((leg, kind_name("rev", y)) for y in reversions)
    return out


def chain_plan(after: str = "T626_plant_prev", need_text: str = MINI_PASS) -> dict:
    """The full design as an after_job.py plan: 2 legs x (n0 + 3 drifts + 3 reversions) = 14 heavy steps, one at a time behind the heavy gate, each guarded by the PASS line of the mini report."""
    need = [os.path.relpath(REPORT_MINI, ROOT).replace("\\", "/") + ":" + need_text]
    steps = []
    for leg, kind in world_list():
        mode, size = parse_kind(kind)
        what = {"norm": "the unplanted control (decimal rewrite, zero offset)", "drift": "drift %g pips/day" % size, "rev": "reversion %g of the step per hour" % size}[mode]
        steps.append({"name": "T626 plant %s %s (%s)" % (leg, kind, what), "cmd": ["python", "-u", "-X", "utf8", "scripts/t626_plant.py", "--one", leg, kind], "heavy": True, "needs": list(need)})
    steps.append({"name": "T626 plant score (local, no engine)", "cmd": ["python", "-u", "-X", "utf8", "scripts/t626_plant.py", "--score"], "heavy": False, "needs": list(need)})
    return {"job": after, "max_wait_h": 20, "then": steps,
            "note": "T-626 full design: 14 local worlds (EURUSD, USDJPY), each a heavy step behind scripts/heavy_gate.py, then the scorer (--score, no engine); a world that already has a record is SKIPPED by --one "
                    "(EURUSD n0 and r0p03 come from the mini-run); the main session launches it (after_job.py --plan); the farm has no copy of these tapes, so this plan is LOCAL."}


# ------------------------------------------------------------------------------------------------ self-test

def _tiny_source(td: str, symbol: str = "EURUSD", days: int = 3, start: str = "2024-03-04", path_fn=None):
    """A tiny on-grid 5-digit tape: one tick per minute for `days` days from `start`, bid = 110000 points + a slow wave, ask = bid + 10 points; plus one H1 rates file. Returns (tape path, rates path, t, bid_i, ask_i)."""
    import pandas as pd
    import pyarrow.parquet as pq
    from scripts import tape_transforms as tt
    d0 = parse_day(start)
    d1 = d0 + dt.timedelta(days=days)
    t = utc_ns(d0) + np.arange(days * 1440, dtype=np.int64) * NS_MIN
    bid_i = 110000 + np.rint(300 * np.sin(np.arange(len(t)) / 500.0)).astype(np.int64)
    ask_i = bid_i + 10
    path = (path_fn or _tc()._cache_path)(symbol, d0, d1, td)
    w = pq.ParquetWriter(path, tt._tick_schema())
    tt._write_tick_batch(w, t, bid_i / 1e5, ask_i / 1e5)
    w.close()
    with io.open(path + ".quality.json", "w", encoding="utf-8") as f:
        json.dump({"symbol": symbol, "verified": True, "gaps": []}, f)
    hours = t[::60]
    rp = os.path.join(td, "%s_H1_%s_%s_0123456789abcdef_rates.parquet" % (symbol, start, d1.strftime("%Y-%m-%d")))
    pd.DataFrame({"time": (hours // NS_SEC).astype(np.int64), "open": bid_i[::60] / 1e5, "high": bid_i[::60] / 1e5 + 5e-5, "low": bid_i[::60] / 1e5 - 5e-5, "close": bid_i[::60] / 1e5,
                  "tick_volume": np.full(len(hours), 60, dtype=np.uint64), "spread": np.full(len(hours), 10, dtype=np.int32), "real_volume": np.zeros(len(hours), dtype=np.uint64)}).to_parquet(rp, index=False)
    return path, rp, t, bid_i, ask_i


def _read_tape(path: str):
    import pyarrow.parquet as pq
    tbl = pq.read_table(path, columns=["time", "bid", "ask"])
    return tbl.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64), tbl.column("bid").to_numpy(), tbl.column("ask").to_numpy()


def _md5(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def self_test() -> int:
    n = [0]

    def check(cond, msg):
        n[0] += 1
        if not cond:
            raise AssertionError("check %d: %s" % (n[0], msg))
    facts = {"leg": "EURUSD", "digits": 5, "point": 1e-5, "pip": 1e-4, "pip_points": 10, "spec": False}
    # kinds
    check(parse_kind("raw0") == ("raw", 0.0) and parse_kind("n0") == ("norm", 0.0) and parse_kind("d2") == ("drift", 2.0) and parse_kind("d0p5") == ("drift", 0.5) and parse_kind("dm1") == ("drift", -1.0)
          and parse_kind("r0p1") == ("rev", 0.1) and parse_kind("r0p01") == ("rev", 0.01), "parse_kind")
    for mode, size in (("drift", 2.0), ("drift", 0.5), ("drift", -1.5), ("rev", 0.01), ("rev", 0.1), ("norm", 0.0), ("raw", 0.0)):
        check(parse_kind(kind_name(mode, size)) == (mode, size), "kind_name round trip %s %s" % (mode, size))
    for bad in ("d", "x1", "d1.5", "n1", ""):
        try:
            parse_kind(bad)
            check(False, "parse_kind accepted %r" % bad)
        except ValueError:
            pass
    # the drift function: exact at whole days, 0 before, frozen after, sign
    t0, t1 = utc_ns(parse_day("2024-03-04")), utc_ns(parse_day("2024-03-07"))
    ts = np.array([t0 - NS_DAY, t0, t0 + NS_DAY, t0 + 2 * NS_DAY, t0 + 2 * NS_DAY + NS_HOUR * 12, t1, t1 + 10 * NS_DAY], dtype=np.int64)
    check(drift_offsets(ts, 2.0, 10, t0, t1).tolist() == [0, 0, 20, 40, 50, 60, 60], "drift: 2 pips/day = 20 points/day at whole days, 0 before, frozen at 60 after the window: %s" % drift_offsets(ts, 2.0, 10, t0, t1).tolist())
    check(drift_offsets(ts, -1.0, 10, t0, t1).tolist() == [0, 0, -10, -20, -25, -30, -30], "drift: negative X")
    check(drift_offsets(ts, 0.5, 10, t0, t1).tolist() == [0, 0, 5, 10, 12, 15, 15], "drift: 0.5 pips/day rounds half to even at 12.5 -> 12")
    # the reversion state machine on a ramp: 1.5 steps up in the first hour, then flat (one tick per minute); S = 100 points, Y = 0.1 (10 points per hour)
    S = 100.0
    rv = Reversion(S, 0.1, t0, t1)
    tt_ = t0 + np.arange(240, dtype=np.int64) * NS_MIN
    mid = np.where(np.arange(240) < 60, 100000 + np.arange(240) * 2.5, 100000 + 59 * 2.5)               # +147.5 points in 59 minutes, then flat
    bid = np.rint(mid - 5).astype(np.int64)
    ask = bid + 10
    off = rv.apply(tt_, bid, ask)
    check(rv.jumps == 1 and rv.updates == 240, "reversion: one anchor jump on a 1.5-step ramp, 240 minute updates (%d, %d)" % (rv.jumps, rv.updates))
    check(off[0] == 0 and off[1] == 0, "reversion: the first update sets the anchor with a zero offset, the second minute moves by at most v*dt = 10/60 < 0.5 point")
    # after the jump the anchor is 100 above the start; the ramp ends at +147.5 so the residual gap is 47.5 points, removed at 10 points per hour (10/60 per minute): gone after ~285 minutes - at minute 239 still pulling
    g_end = mid[-1] + off[-1] - (100000 + S)
    check(0 < g_end < 47.5 and off[-1] < 0, "reversion: at the end the transformed mid is still above the crossed level, the offset negative and shrinking the gap (gap %.1f, offset %d)" % (g_end, off[-1]))
    pulled = 47.5 - g_end
    check(abs(pulled - (10.0 / 60.0) * 239) < 1.0, "reversion: the pull runs from the second minute on, 10 points per hour: 239 minutes remove 39.8 points (%.1f); the ramp outruns it (2.5 points a minute), so the crossing comes at minute 43, not 40" % pulled)
    # the pull never overshoots: a tape that rises one step then stays exactly there -> the offset goes to 0 and stays
    rv2 = Reversion(S, 1.0, t0, t1)
    mid2 = np.where(np.arange(240) < 10, 100000 + np.arange(240) * 10.0, 100000 + 90.0)
    mid2[10:] = 100000 + 120.0                                                                            # jump beyond one step at minute 10, then flat at +120
    b2 = np.rint(mid2 - 5).astype(np.int64)
    off2 = rv2.apply(tt_, b2, b2 + 10)
    check(rv2.jumps == 1 and off2[-1] == -20 and (off2[60:] == -20).all(), "reversion: Y = 1 (100 points per hour) removes the 20-point residual within the hour and then stops at the anchor: last %d" % off2[-1])
    check(rv2.overshoots == 0 and rv2.reached_anchor >= 1 and abs(rv2.max_gap - 105.0) < 1e-6, "reversion: the pull that could pass the anchor stops ON it (the largest gap 105 = the jump to +120 minus the 15 points pulled during the ramp) (reached %d times, overshoots %d, largest gap %.1f)" % (rv2.reached_anchor, rv2.overshoots, rv2.max_gap))
    rvx = Reversion(S, 1.0, t0, t1)
    rvx.apply(tt_[:2], np.array([100000, 100030], dtype=np.int64), np.array([100010, 100040], dtype=np.int64))
    rvx.u = -40.0                                                   # a state planted past the anchor by hand: the pull must move BACK toward the anchor, never further
    rvx._update(int(t0 + 2 * NS_MIN), 100035.0)
    check(rvx.overshoots == 0 and rvx.u > -40.0, "reversion: from a state already past the anchor the pull moves back toward it (u %.2f)" % rvx.u)
    # zero strength = identity; a weekend counts as one hour (dt capped)
    rv0 = Reversion(S, 0.0, t0, t1)
    check(int(np.abs(rv0.apply(tt_, bid, ask)).max()) == 0 and rv0.jumps == 1, "reversion: Y = 0 plants nothing but still counts the crossing")
    rv3 = Reversion(S, 0.1, t0, t1)
    rv3.apply(np.array([t0, t0 + 3 * NS_DAY - NS_HOUR], dtype=np.int64), np.array([100000, 100050], dtype=np.int64), np.array([100010, 100060], dtype=np.int64))
    check(rv3.updates == 2 and abs(rv3.u + 10.0) < 1e-9, "reversion: a 71-hour gap counts as one hour: the pull is 10 points, not 710 (u=%.3f)" % rv3.u)
    # offsets_at: piecewise constant, 0 before the first series time
    st_, su_ = np.array([10, 20, 30], dtype=np.int64), np.array([1, 2, 3], dtype=np.int64)
    check(offsets_at(np.array([5, 10, 15, 25, 30, 99]), st_, su_).tolist() == [0, 1, 1, 2, 3, 3], "offsets_at")
    check(offsets_at(np.array([5, 10]), np.array([], dtype=np.int64), np.array([], dtype=np.int64)).tolist() == [0, 0], "offsets_at: empty series")
    # worlds on a tiny tape (no engine)
    with tempfile.TemporaryDirectory() as td:
        srcdir = os.path.join(td, "src")
        os.makedirs(srcdir)
        src, rates, t, bid_i, ask_i = _tiny_source(srcdir)
        window = ("2024-03-04", "2024-03-07")
        # raw0: byte-identical copy of the tape and of the rates file
        out = os.path.join(td, "w_raw0")
        info = build_world("EURUSD", "raw0", out, window, facts, src, rates=[rates], log=lambda *_: None)
        check(_md5(os.path.join(out, os.path.basename(src))) == _md5(src) and _md5(os.path.join(out, os.path.basename(rates))) == _md5(rates), "raw0: tape and rates byte-identical")
        check(info["mode"] == "raw" and info["rates"]["copied"] == 1 and os.path.exists(os.path.join(out, "pip_sizes.json")), "raw0: facts, pip file")
        # n0: the decimal rewrite of an on-grid source gives the same arrays (time, bid, ask) and the rates copied byte for byte
        out = os.path.join(td, "w_n0")
        info = build_world("EURUSD", "n0", out, window, facts, src, rates=[rates], log=lambda *_: None)
        t2, b2_, a2 = _read_tape(os.path.join(out, os.path.basename(src)))
        t1_, b1, a1 = _read_tape(src)
        check(t2.tobytes() == t1_.tobytes() and b2_.tobytes() == b1.tobytes() and a2.tobytes() == a1.tobytes(), "n0: the unplanted output is byte-identical to the input (time, bid, ask arrays)")
        check(info["rewritten"] == 0 and info["off_min"] == 0 and info["off_max"] == 0 and info["rates"]["copied"] == 1 and info["ticks"] == len(t), "n0: zero offset, nothing rewritten, rates copied")
        check(_md5(os.path.join(out, os.path.basename(rates))) == _md5(rates), "n0: rates byte-identical")
        q = json.load(io.open(os.path.join(out, os.path.basename(src)) + ".quality.json", encoding="utf-8"))
        check(q["verified"] is True and q["synthetic_transform"]["t626_kind"] == "n0", "n0: the quality sidecar is the source's plus the transform")
        # d2: the planted drift equals X - 20 points per whole day on every tick, spread preserved, bars shifted by the offset at their time
        out = os.path.join(td, "w_d2")
        info = build_world("EURUSD", "d2", out, window, facts, src, rates=[rates], log=lambda *_: None)
        t3, b3, a3 = _read_tape(os.path.join(out, os.path.basename(src)))
        b3i, a3i = np.rint(b3 * 1e5).astype(np.int64), np.rint(a3 * 1e5).astype(np.int64)
        d_b = b3i - bid_i
        check((a3i - b3i == 10).all(), "d2: the spread of every tick is preserved")
        days = (t - t[0]) / NS_DAY
        check((d_b == np.rint(20 * days).astype(np.int64)).all(), "d2: the planted offset equals 2 pips/day x elapsed days on every tick")
        for k in range(3):
            i = k * 1440
            check(d_b[i] == 20 * k, "d2: at day %d the offset is exactly %d points (%d)" % (k, 20 * k, d_b[i]))
        check(info["off_last"] == int(round(20 * (len(t) - 1) / 1440.0)) and info["off_min"] == 0 and info["ticks"] == len(t) and info["rewritten"] == 0, "d2: offset stats %s" % {k: info[k] for k in ("off_min", "off_max", "off_last")})
        check(info["price_sha"] != build_world("EURUSD", "n0", os.path.join(td, "w_n0b"), window, facts, src, rates=[rates], log=lambda *_: None)["price_sha"], "d2: the price digest differs from n0's")
        import pandas as pd
        r0, r2 = pd.read_parquet(rates), pd.read_parquet(os.path.join(out, os.path.basename(rates)))
        dc = np.rint((r2["close"].to_numpy() - r0["close"].to_numpy()) * 1e5).astype(np.int64)
        exp = drift_offsets(r0["time"].to_numpy().astype(np.int64) * NS_SEC, 2.0, 10, utc_ns(parse_day(window[0])), utc_ns(parse_day(window[1])))
        check((dc == exp).all() and dc[24] == 20 and dc[0] == 0, "d2: the H1 bars are shifted by the offset at the bar's time (bar 24 = +20 points)")
        check((np.rint((r2["high"].to_numpy() - r0["high"].to_numpy()) * 1e5).astype(np.int64) == exp).all(), "d2: high shifted like close")
        check(info["rates"]["shifted"] == 1 and info["rates"]["max_abs_offset"] == int(exp.max()) and info["rates"]["broken"] == 0, "d2: rates facts")
        bad = os.path.join(srcdir, "EURUSD_H1_2024-01-01_2024-02-01_fedcba9876543210_rates.parquet")
        with open(bad, "wb") as f:
            f.write(b"not a parquet")
        out = os.path.join(td, "w_d2bad")
        info_b = build_world("EURUSD", "d2", out, window, facts, src, rates=[rates, bad], log=lambda *_: None)
        check(info_b["rates"]["broken"] == 1 and info_b["rates"]["shifted"] == 1 and _md5(os.path.join(out, os.path.basename(bad))) == _md5(bad), "d2: an unreadable rates file is carried byte for byte and counted, the readable one still shifted")
        # a narrower planting window: 0 before it, frozen after it
        out = os.path.join(td, "w_d2w")
        build_world("EURUSD", "d2", out, ("2024-03-05", "2024-03-06"), facts, src, rates=[rates], log=lambda *_: None)
        _t, b4, _a = _read_tape(os.path.join(out, os.path.basename(src)))
        d4 = np.rint(b4 * 1e5).astype(np.int64) - bid_i
        check((d4[:1440] == 0).all() and d4[1440 + 720] == 10 and (d4[2880:] == 20).all(), "d2 on 2024-03-05..06: 0 on the day before, 10 at its noon, frozen at 20 on the day after")
        # a negative drift
        out = os.path.join(td, "w_dm1")
        info = build_world("EURUSD", "dm1", out, window, facts, src, rates=[rates], log=lambda *_: None)
        check(info["off_min"] == -int(round(10 * (len(t) - 1) / 1440.0)) and info["off_max"] == 0, "dm1: negative offsets")
        # r0p1 with a 5-pip step on the wave: anchors jump, the offset series feeds the bars, spread preserved
        out = os.path.join(td, "w_r")
        info = build_world("EURUSD", "r0p1", out, window, facts, src, step_pips=5.0, rates=[rates], log=lambda *_: None)
        t5, b5, a5 = _read_tape(os.path.join(out, os.path.basename(src)))
        b5i, a5i = np.rint(b5 * 1e5).astype(np.int64), np.rint(a5 * 1e5).astype(np.int64)
        check((a5i - b5i == 10).all() and info["step_points"] == 50.0 and info["pull_points_per_hour"] == 5.0 and info["anchor_jumps"] > 0 and info["minute_updates"] == len(t), "r0p1: spread preserved, step 50 points, pull 5 points/hour, %d jumps" % info["anchor_jumps"])
        check(info["overshoots"] == 0 and info["spread_mean"] == 10.0 and info["reached_anchor"] >= 0, "r0p1: no overshoot, mean spread 10 points (the offset itself is NOT bounded by one step: it carries over anchor jumps, %.1f points here)" % info["max_abs_offset"])
        off5 = b5i - bid_i
        check(int(np.abs(off5).max()) > 0 and off5[0] == 0, "r0p1: a non-zero offset was planted (max |offset| %d)" % int(np.abs(off5).max()))
        frac_last = (t[-1] - utc_ns(parse_day(window[0]))) / float(utc_ns(parse_day(window[1])) - utc_ns(parse_day(window[0])))
        check(abs(int(off5[-1]) - (int(np.rint(info["pull_only_end_points"])) - int(np.rint(info["detrend_end_points"] * frac_last)))) == 0 and abs(int(off5[-1])) <= 1 + abs(info["detrend_end_points"]) / 4320.0 + 1,
              "r0p1: the detrended offset ends at ~0 (last %d, the pull alone ended at %.1f)" % (int(off5[-1]), info["pull_only_end_points"]))
        check(abs(info["detrend_end_points"] - info["pull_only_end_points"]) < 1e-9, "r0p1: the pre-pass reproduces the main pass's pull to the bit (%.6f vs %.6f)" % (info["detrend_end_points"], info["pull_only_end_points"]))
        check(detrend_offsets(np.array([t[0] - NS_DAY, t[0], t[0] + 3 * NS_DAY, t[0] + 9 * NS_DAY]), 30.0, int(t[0]), int(t[0]) + 3 * NS_DAY).tolist() == [0, 0, 30, 30], "detrend_offsets: 0 before, u_end at and after the window end")
        r5 = pd.read_parquet(os.path.join(out, os.path.basename(rates)))
        dc5 = np.rint((r5["close"].to_numpy() - r0["close"].to_numpy()) * 1e5).astype(np.int64)
        check((dc5 == off5[::60]).all(), "r0p1: every H1 bar is shifted by the tick offset at the bar's time")
        # the step must be known for a reversion
        try:
            build_world("EURUSD", "r0p1", os.path.join(td, "w_r2"), window, facts, src, rates=[rates], log=lambda *_: None)
            check(False, "a reversion without a step was accepted")
        except (TypeError, SystemExit):
            pass
        # run_world with a fake runner: the record, the document, the removal of the world dir
        fake_card = {"config": {"grid_step_base_pips_buy": 47}, "test_runs": [{"engine": "python", "period": ["2024-03-04", "2024-03-07"], "deposit": 90000.0, "net_profit": 1.0, "net_profit_liquidation": 0.5, "trades": 3, "_tick_count": len(t), "tested_at": "x"},
                                                                              {"engine": "python", "period": ["2024-03-04", "2024-03-07"], "deposit": 1180.0, "net_profit": 1.0, "net_profit_liquidation": 0.5, "trades": 3, "tested_at": "y"}]}
        check(card_reference(fake_card)["deposit"] == 90000.0 and champion_step_pips(fake_card) == 47.0, "card_reference picks the 90000 run; the step is the card's")
        seen = {}

        def fake_runner(req):
            seen.update(req)
            check(os.path.exists(os.path.join(req["cache_dir"], os.path.basename(src))) and os.path.exists(os.path.join(req["cache_dir"], "pip_sizes.json")), "the runner sees the world's tape and pip file")
            ep0 = utc_ns(parse_day("2024-03-04")) // NS_SEC
            side = {"hour_epoch": [ep0 + 3600 * h for h in range(72)], "floating_close": [-1.0 * (h % 5) for h in range(72)], "floating_min": [-2.0 * (h % 5) for h in range(72)], "margin_close": [10.0] * 72}
            cyc = [{"direction": "buy", "levels": 1, "open_time": "2024-03-04 01:00:00", "close_time": "2024-03-04 05:00:00", "lifetime_hours": 4.0, "profit": 0.5, "closed": True, "close_reason": "tp"}]
            return {"hourly_curves": {"long": side, "short": dict(side)}, "cycles": cyc, "stop_out": None, "tick_count": len(t), "peak_memory_mb": 1.0, "seconds": 0.1, "tick_cache_sha256": "x",
                    "metrics": {"net_profit": 1.0, "net_profit_liquidation": 0.5, "trades": 3}}
        scratch, recs = os.path.join(td, "scratch"), os.path.join(td, "recs")
        os.makedirs(scratch)
        try:
            rp = run_world("EURUSD", "d2", scratch=scratch, records=recs, runner=fake_runner, card_fn=lambda _l: ("CAT", "rid12345", fake_card), facts=facts, src_path=src, main_cache=srcdir, log=lambda *_: None)
            rec = read_record(rp)
            check(seen["deposit"] == 90000.0 and seen["date_from"] == "2024-03-04" and seen["date_to"] == "2024-03-07" and seen["catalog"] == "CAT" and seen["run_id"] == "rid12345", "run_world: the card's route (deposit, period, champion)")
            check(rec["metrics"]["net_profit"] == 1.0 and rec["tape"]["off_last"] == 60 and rec["champion"] == ["CAT", "rid12345"] and rec["card_reference"]["net_profit"] == 1.0 and "numbers" in rec and rec["kind"] == "d2", "run_world: the record")
            check(not os.path.isdir(os.path.join(scratch, "EURUSD_d2")), "run_world: the world dir is removed")
            run_world("EURUSD", "raw0", scratch=scratch, records=recs, runner=fake_runner, card_fn=lambda _l: ("CAT", "rid12345", fake_card), facts=facts, src_path=src, main_cache=srcdir, log=lambda *_: None)
            run_world("EURUSD", "n0", scratch=scratch, records=recs, runner=fake_runner, card_fn=lambda _l: ("CAT", "rid12345", fake_card), facts=facts, src_path=src, main_cache=srcdir, log=lambda *_: None)
            run_world("EURUSD", "r0p1", step_pips=5.0, scratch=scratch, records=recs, runner=fake_runner, card_fn=lambda _l: ("CAT", "rid12345", fake_card), facts=facts, src_path=src, main_cache=srcdir, log=lambda *_: None)

            def no_runner(req):
                raise AssertionError("a world with a record was recomputed")
            logs_ = []
            rp_skip = run_world("EURUSD", "n0", scratch=scratch, records=recs, runner=no_runner, card_fn=lambda _l: ("CAT", "rid12345", fake_card), facts=facts, src_path=src, main_cache=srcdir, log=logs_.append)
            check(rp_skip == record_path(recs, "EURUSD", "n0") and any("record exists, skipped" in x for x in logs_), "run_world: a world with a record is skipped, the engine is not started")
            calls = []
            run_world("EURUSD", "n0", scratch=scratch, records=recs, runner=lambda req: calls.append(1) or fake_runner(req), card_fn=lambda _l: ("CAT", "rid12345", fake_card), facts=facts, src_path=src, main_cache=srcdir,
                      log=lambda *_: None, force=True)
            check(calls == [1], "run_world: force recomputes")
        except SystemExit as e:
            if "build_document" in str(e) or "hourly" in str(e):
                raise
            raise
        recs_ = {k: read_record(record_path(recs, "EURUSD", k)) for k in ("raw0", "n0", "d2")}
        checks = judge_mini(recs_)
        names = [c[0] for c in checks]
        check(names == ["raw0 = card", "n0 tie noise (reference)", "d2 beyond the floor", "d2 path fired"], "judge_mini: the four checks %s" % names)
        check(checks[0][1] is True and checks[3][1] is True and checks[2][1] is False, "judge_mini: raw0 equals the fake card, the path fired, a zero difference is INSIDE the floor")
        recs_["d2"]["metrics"]["net_profit_liquidation"] = 0.5 + 2500.0
        check(judge_mini(recs_)[2][1] is True and "BEYOND the max" in judge_mini(recs_)[2][2], "judge_mini: +2500 is beyond the max floor")
        recs_["d2"]["metrics"]["net_profit_liquidation"] = 0.5 + 300.0
        check(judge_mini(recs_)[2][1] is False and "beyond the median only" in judge_mini(recs_)[2][2], "judge_mini: +300 is beyond the median only")
        recs_["raw0"]["metrics"]["net_profit"] = 1.01
        check(judge_mini(recs_)[0][1] is False, "judge_mini: a cent off the card fails raw0")
        recs_["raw0"]["metrics"]["net_profit"] = 1.0
        rv_recs = dict(recs_, r0p1=read_record(record_path(recs, "EURUSD", "r0p1")))
        rv_checks = {c[0]: c for c in judge_mini(rv_recs)}
        check(rv_checks["r0p1 path fired"][1] is True and "anchor jumps" in rv_checks["r0p1 path fired"][2] and "OVERSHOT it in 0" in rv_checks["r0p1 path fired"][2], "judge_mini: the reversion path check names the jumps and zero overshoots")
        rv_recs["r0p1"]["tape"]["overshoots"] = 1
        check({c[0]: c for c in judge_mini(rv_recs)}["r0p1 path fired"][1] is False, "judge_mini: one overshoot fails the reversion path")
        rv_recs["r0p1"]["tape"]["overshoots"], rv_recs["r0p1"]["tape"]["anchor_jumps"] = 0, 0
        check({c[0]: c for c in judge_mini(rv_recs)}["r0p1 path fired"][1] is False, "judge_mini: no anchor jump fails the reversion path")
        recs_["raw0"]["metrics"]["net_profit"] = 1.01
        text = mini_report("EURUSD", ("raw0", "n0", "d2"), recs)
        check("ПРОИСХОЖДЕНИЕ" in text and ("SUMMARY: MINI FAIL" in text) and "ГРАНИЦА КОРПУСА" in text and "d2 " in text, "mini_report: origin line, summary, caveat kinds")
        check(not re.search(r"[\u2212\u00d7\u2248\u2264\u2265\u00b1]\s*\d|\d\s*[\u2212\u00d7\u2248\u2264\u2265\u00b1]", text), "mini_report: ASCII math only")
    # the scorer, on fake records: EURUSD sees drift from 0.3, reversion from 0.03; USDJPY sees drift from 1.0, no reversion
    def frec(liq, income, floor_, mode="norm", size=0.0, step=470.0, spread=None, first=(0, 100000, 100010), last=(0, 106570, 106580), sw=("2022-06-01", "2026-07-28")):
        tape = {"first": list(first), "last": list(last), "source_window": list(sw), "step_points": step if mode == "rev" else None}
        if spread is not None:
            tape["spread_mean"] = spread
        return {"mode": mode, "size": size, "metrics": {"net_profit_liquidation": liq, "trades": 900}, "numbers": {"income": income, "floor": floor_}, "tape": tape, "facts": {"pip_points": 10}}
    fake = {("EURUSD", "n0"): frec(4700.0, 4800.0, 1200.0, spread=10.0),
            ("EURUSD", "d0p1"): frec(4000.0, 4100.0, 1300.0, "drift", 0.1), ("EURUSD", "d0p3"): frec(1000.0, 1100.0, 3000.0, "drift", 0.3), ("EURUSD", "d1"): frec(-9000.0, -8900.0, 12000.0, "drift", 1.0),
            ("EURUSD", "r0p01"): frec(5000.0, 5100.0, 1200.0, "rev", 0.01), ("EURUSD", "r0p03"): frec(8000.0, 8100.0, 1100.0, "rev", 0.03), ("EURUSD", "r0p1"): frec(15000.0, 15100.0, 1000.0, "rev", 0.1),
            ("USDJPY", "n0"): frec(3000.0, 3100.0, 1000.0, spread=20.0, first=(0, 140000, 140020), last=(0, 141000, 141020)),
            ("USDJPY", "d0p1"): frec(2900.0, 3000.0, 1000.0, "drift", 0.1), ("USDJPY", "d0p3"): frec(2500.0, 2600.0, 1100.0, "drift", 0.3), ("USDJPY", "d1"): frec(-1000.0, -900.0, 4000.0, "drift", 1.0),
            ("USDJPY", "r0p01"): frec(3100.0, 3200.0, 1000.0, "rev", 0.01, step=300.0), ("USDJPY", "r0p03"): frec(3200.0, 3300.0, 1000.0, "rev", 0.03, step=300.0), ("USDJPY", "r0p1"): frec(4000.0, 4100.0, 1000.0, "rev", 0.1, step=300.0)}
    ce, cj = curve(fake, "EURUSD"), curve(fake, "USDJPY")
    check(ce["smallest"] == {"drift": 0.3, "rev": 0.03} and cj["smallest"] == {"drift": 1.0, "rev": None}, "curve: the smallest sizes beyond the max floor %s %s" % (ce["smallest"], cj["smallest"]))
    check(abs(ce["real_drift"] - 657.0 / 1518) < 1e-9 and ce["spread"] == 10.0 and abs(_row(ce, "rev", 0.03)["spreads"] - 4 * 0.03 * 470.0 / 10.0) < 1e-9, "curve: real drift from the n0 tape, spreads of a reversion")
    check(abs(_row(ce, "drift", 1.0)["d_ratio"] - (-8900.0 / 12000.0 - 4.0)) < 1e-9 and abs(ce["rows"][0]["err_ratio"] - 2293.0 / 1200.0) < 1e-9, "curve: d ratio and the error bar of the ratio")
    check(_row(ce, "drift", 0.1)["beyond"] is False and _row(ce, "drift", 0.1)["beyond_median"] is True, "curve: 700 is beyond the median only")
    pr = {pid: (w, t) for pid, w, t in score_predictions([ce, cj])}
    check(pr["(1)"][0] == "MISS" and "EURUSD smallest drift beyond the floor 0.3" in pr["(1)"][1], "predict (1): EURUSD detects 0.3 < 0.5 -> MISS %s" % (pr["(1)"],))
    check(pr["(2)"][0] == "HIT" and "5.64 spreads" in pr["(2)"][1], "predict (2): EURUSD's smallest detected reversion is 5.64 spreads >= 2, USDJPY none detected while 6 spreads were planted: HIT %s" % (pr["(2)"],))
    check(pr["(3)"][0] == "MISS" and "EURUSD |real drift| 0.433 pips/day >= the threshold 0.3" in pr["(3)"][1] and "USDJPY |real drift| 0.066 pips/day < the threshold 1" in pr["(3)"][1], "predict (3): %s" % (pr["(3)"],))
    check(pr["(4)"][0] == "HIT" and "-700 / -3700 / -13700" in pr["(4)"][1], "predict (4): monotone on both legs %s" % (pr["(4)"],))
    check(pr["(5)"][0] == "MISS" and "r0p01" in pr["(5)"][1], "predict (5): the reversion nearest 2 spreads RAISES the ratio more than the falling d1 -> MISS %s" % (pr["(5)"],))
    fake2 = dict(fake)
    fake2[("EURUSD", "d1")] = frec(4600.0, 4700.0, 1200.0, "drift", 1.0)
    check({pid: w for pid, w, _t in score_predictions([curve(fake2, "EURUSD"), cj])}["(4)"] == "MISS", "predict (4): a non-monotone response is a MISS")
    check([w for _p, w, _t in score_predictions([ce, curve({}, "USDJPY")])] == ["OPEN"] * 5, "predictions: a missing control leaves all five OPEN")
    rep = score_report(fake)
    check("ПРОИСХОЖДЕНИЕ" in rep and "SMALLEST BEYOND THE FLOOR: drift 0.3 pips/day, reversion 0.03" in rep and "ГРАНИЦА КОРПУСА" in rep and "DEBT, owner T-626" in rep and "(1) MISS" in rep, "score_report: origin, smallest line, caveat kinds, prediction words")
    check(not re.search(r"[\u2212\u00d7\u2248\u2264\u2265\u00b1]\s*\d|\d\s*[\u2212\u00d7\u2248\u2264\u2265\u00b1]", rep), "score_report: ASCII math only")
    # the plan
    plan = chain_plan()
    heavy = [s for s in plan["then"] if s["heavy"]]
    check(plan["max_wait_h"] == 20 and plan["job"] == "T626_plant_prev" and len(plan["then"]) == 15 and len(heavy) == 14, "chain_plan: 14 heavy steps + the scorer")
    check(plan["then"][-1]["cmd"][-1] == "--score" and plan["then"][-1]["heavy"] is False and plan["then"][-1]["needs"] == heavy[0]["needs"], "chain_plan: the last step is the local scorer behind the same guard")
    names = [s["name"] for s in heavy]
    check(len(set(names)) == 14 and all(s["needs"] == ["docs/reports/T626_plant_mini.txt:" + MINI_PASS] and s["cmd"][4:7] == ["scripts/t626_plant.py", "--one", s["cmd"][6]] for s in heavy), "chain_plan: unique names, the needs guard, the --one command")
    kinds = sorted(set(s["cmd"][7] for s in heavy))
    check(kinds == ["d0p1", "d0p3", "d1", "n0", "r0p03", "r0p1", "r0p3"] and sorted(set(s["cmd"][6] for s in heavy)) == ["EURUSD", "USDJPY"], "chain_plan: the 7 kinds x 2 legs: %s" % kinds)
    check(_world_cmd("EURUSD", "d2")[-3:] == ["--one", "EURUSD", "d2"], "_world_cmd")
    print("t626_plant self-test OK (%d checks)" % n[0])
    return 0


# ------------------------------------------------------------------------------------------------ main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-626: planted drift / grid-step reversion worlds for the champion")
    ap.add_argument("--one", nargs=2, metavar=("LEG", "KIND"), help="one world: write, run the champion on the card's route, record, remove the world dir")
    ap.add_argument("--write", nargs=2, metavar=("LEG", "KIND"), help="write the world only (no engine) into --out")
    ap.add_argument("--out", help="--write: the cache dir to write into")
    ap.add_argument("--window", nargs=2, metavar=("FROM", "TO"), help="the planting window (default: the card's period)")
    ap.add_argument("--step", type=float, help="the grid step in pips for a reversion world (default: the champion card's grid_step_base_pips_buy)")
    ap.add_argument("--keep", action="store_true", help="--one: keep the world dir")
    ap.add_argument("--force", action="store_true", help="--one: recompute a world that already has a record")
    ap.add_argument("--score", action="store_true", help="the sensitivity curve per leg from the records, the smallest X and Y beyond the noise floor, the scoring of predict_1101 (writes docs/reports/T626_plant_score.txt)")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: EURUSD raw0, n0, d2 one process at a time, then the report")
    ap.add_argument("--kinds", default=",".join(MINI_KINDS), help="--mini: the kinds (default raw0,n0,d2)")
    ap.add_argument("--report-only", action="store_true", help="--mini: only re-judge the records")
    ap.add_argument("--plan", action="store_true", help="print the 14-job chain plan")
    ap.add_argument("--write-plan", action="store_true", help="--plan: write it to logs/chains/T626_plant_plan.json")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        plan = chain_plan()
        text = json.dumps(plan, indent=1, ensure_ascii=False)
        if a.write_plan:
            os.makedirs(os.path.dirname(PLAN_PATH), exist_ok=True)
            with io.open(PLAN_PATH, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
            print("written %s (%d steps, not launched)" % (PLAN_PATH, len(plan["then"])))
        else:
            print(text)
        return 0
    if a.score:
        text = score_report(load_records())
        with io.open(REPORT_SCORE, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(text)
        return 0
    if a.mini:
        return run_mini(tuple(a.kinds.split(",")), report_only=a.report_only)
    if a.write:
        if not a.out:
            raise SystemExit("--write needs --out DIR")
        leg, kind = a.write
        cat, rid, card = champion_card(leg)
        ref = card_reference(card)
        window = tuple(a.window) if a.window else tuple(ref["period"])
        facts = leg_facts(leg)
        from scripts import tape_transforms as tt
        src = tt.locate_source_parquet(leg, parse_day(window[0]), parse_day(window[1]), MAIN_CACHE)
        step = a.step if a.step is not None else (champion_step_pips(card) if parse_kind(kind)[0] == "rev" else None)
        info = build_world(leg, kind, a.out, window, facts, src, step)
        print(json.dumps({k: v for k, v in info.items() if k != "series"}, indent=1, default=str))
        return 0
    if a.one:
        leg, kind = a.one
        run_world(leg, kind, window=a.window, step_pips=a.step, keep=a.keep, force=a.force)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
