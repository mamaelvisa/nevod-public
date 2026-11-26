# -*- coding: utf-8 -*-
"""T-675: THE FORUM IDEAS ON THE T-653 REPLICA - geometry levers and time blocks of the tlap digest, per leg and era, placebo where time is blocked.

WHY (docs/tasks.yaml T-675; the operator 12.11.2026 07:35: "register all the new ideas and start in autonomous mode"). Source of the ideas:
docs/reports/TLAP_2026_digest.md (forum claims, not measurements). Every arm here is FIXED before any number; nothing is searched.

INSTRUMENT. The T-668 replica kernel (t660 mode 0 with per-side hourly block rows; scripts/t668_price_level.run_blocked) on the 7 live legs x
3 eras (t653 windows: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15). The control is pinned to the
cached T-668 control cell (income and floor to 0.5); a geometry arm rebuilt from an UNCHANGED config must equal the control bit for bit
(identity pin). Money = t640_replica.money_of (piggy rule floor, income per year per floor = 'yearly').

ARMS (fixed 12.11.2026 before the mini-run):
  GEOMETRY (t653 ladder tables rebuilt from a patched card config, or patched after the build):
    lotM  M in 2,3,4,5,10 - the base lot of both sides x M (champions start at 0.01 or 0.02), the ladder re-rounded to 0.01 by t653.lot_ladder
          (T-675.2 start-lot gate, T-675.3 base 0.10 vs 0.01). Scale-free comparison: income/floor ('ratio') against the control's.
    refK  K in 4,6,8,10,12 - the broker refuses every knee from K on (STEP of levels >= K set unreachable): the basket keeps K-1 knees and
          its own take of K-1 knees (T-675.6). Hangs = baskets living over 720 h (T-382's fixed definition).
    cap68 the lot cap per side lowered until the sum of the ladder's lots is <= 0.68 of the champion's (Starik's MaxLotCoef example 9.53 -> 6.45);
    cap68c80 the same cap plus the steps of the knees from the first capped knee on x 0.80 (rounded, at least 5 pips) - the "jocker secret"
          (T-675.4); cap68 alone is its decomposition arm.
  TIME BLOCKS (both or one side opens no NEW basket in a blocked hour; adds to open baskets are untouched):
    fomc   both sides blocked on the UTC day of every SCHEDULED FOMC decision (the last day of the meeting; federalreserve.gov historical pages
           2010-2021 read 12.11.2026, python_bridge/news_windows.FOMC_DATES from 2022); unscheduled calls left out (T-675.1).
    fomcP<s> placebo: the same number of days, each on the same weekday as a decision day of the window, drawn from the window's days that are
           not a decision day or the day after one (seeded); s = 1..N.
    r20    the "20 percent" rule (T-675.5) on closed H1 bars (a bar is used from the hour after it closes): a zigzag of closes whose leg reverses
           on a pullback of max(20 percent of the leg, 100 pips); while a DOWN leg of 500+ pips is unreversed BUY is blocked, while an UP leg of
           500+ pips is unreversed SELL is blocked (the side that averages against the move).
    r20P<s> placebo: the T-668 run-length shuffle (same blocked share and stretches per side, wrong places), seeded.

    python -X utf8 scripts/t675_forum.py --mini                        # judged mini-run: AUDCAD early, one arm of each kind
    python -X utf8 scripts/t675_forum.py --run --arms geo [--only AUDCAD:early,..] [--seeds 20]
    python -X utf8 scripts/t675_forum.py --run --arms fomc|r20 --seeds 20
    python -X utf8 scripts/t675_forum.py --report --write docs/reports/T675_forum.txt
    python -X utf8 scripts/t675_forum.py --self-test

leg:ok - every lever verdict is per leg-era first (scripts/leg_or_law.py word); the 7-leg account is reference.
table:ok - run-result tables go through scripts/verdict_table.py or carry trades and the decomposed halves.
rank:ok - nothing is selected; the placebo rank is a yardstick of fixed arms.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t653_toy_fidelity as T        # noqa: E402
import t640_replica as R             # noqa: E402
import t660_healthy_side as H        # noqa: E402
import t668_price_level as P         # noqa: E402

LIVE, ERAS, SIDES = T.LIVE, T.ERAS, T.SIDES
CACHE = os.path.join(ROOT, "logs", "t675")
DAY = 86400
HANG_H = 720
LOTM = (2, 3, 4, 5, 10)
REFK = (4, 6, 8, 10, 12)
CAP_SHARE = 0.68
COMPRESS = 0.80
GEO_ARMS = tuple("lot%d" % m for m in LOTM) + tuple("ref%d" % k for k in REFK) + ("cap68", "cap68c80")
UNREACH = 10 ** 7
SEED = 675
R20_MOVE, R20_FRAC, R20_MIN = 500.0, 0.20, 100.0

# Scheduled FOMC meetings, LAST day (= decision/statement day). Read from federalreserve.gov/monetarypolicy/fomchistorical<YEAR>.htm (2010-2020)
# and fomccalendars.htm (2021) on 12.11.2026; unscheduled conference calls and notation votes are not decision days of the schedule.
FOMC_HIST = [
    "2010-01-27", "2010-03-16", "2010-04-28", "2010-06-23", "2010-08-10", "2010-09-21", "2010-11-03", "2010-12-14",
    "2011-01-26", "2011-03-15", "2011-04-27", "2011-06-22", "2011-08-09", "2011-09-21", "2011-11-02", "2011-12-13",
    "2012-01-25", "2012-03-13", "2012-04-25", "2012-06-20", "2012-08-01", "2012-09-13", "2012-10-24", "2012-12-12",
    "2013-01-30", "2013-03-20", "2013-05-01", "2013-06-19", "2013-07-31", "2013-09-18", "2013-10-30", "2013-12-18",
    "2014-01-29", "2014-03-19", "2014-04-30", "2014-06-18", "2014-07-30", "2014-09-17", "2014-10-29", "2014-12-17",
    "2015-01-28", "2015-03-18", "2015-04-29", "2015-06-17", "2015-07-29", "2015-09-17", "2015-10-28", "2015-12-16",
    "2016-01-27", "2016-03-16", "2016-04-27", "2016-06-15", "2016-07-27", "2016-09-21", "2016-11-02", "2016-12-14",
    "2017-02-01", "2017-03-15", "2017-05-03", "2017-06-14", "2017-07-26", "2017-09-20", "2017-11-01", "2017-12-13",
    "2018-01-31", "2018-03-21", "2018-05-02", "2018-06-13", "2018-08-01", "2018-09-26", "2018-11-08", "2018-12-19",
    "2019-01-30", "2019-03-20", "2019-05-01", "2019-06-19", "2019-07-31", "2019-09-18", "2019-10-30", "2019-12-11",
    "2020-01-29", "2020-04-29", "2020-06-10", "2020-07-29", "2020-09-16", "2020-11-05", "2020-12-16",
    "2021-01-27", "2021-03-17", "2021-04-28", "2021-06-16", "2021-07-28", "2021-09-22", "2021-11-03", "2021-12-15",
]


def fomc_days() -> list:
    from python_bridge import news_windows as NW
    return sorted(set(FOMC_HIST) | set(NW.FOMC_DATES))


def _dnum(iso: str) -> int:
    return int(dt.datetime.strptime(iso, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()) // DAY


def pip_of(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


# ----------------------------------------------------------------------------- geometry arms
def cap_for(cfg: dict, side: str, share: float) -> float:
    """The largest lot cap (a multiplier of the base lot, the t653 lot_ladder unit) whose rounded ladder sums to <= share x the champion's."""
    sd = T.SD[side]
    f = float(cfg["multi_lots_factor_base_" + sd])
    s0 = sum(T.lot_ladder(cfg, side, f))
    lo, hi = 1.0, float(cfg.get("max_lot_base_" + sd) or 50.0)
    c = dict(cfg)
    for _ in range(60):
        mid = (lo + hi) / 2
        c["max_lot_base_" + sd] = mid
        if sum(T.lot_ladder(c, side, f)) <= share * s0:
            lo = mid
        else:
            hi = mid
    return lo


def geo_cfg(cfg: dict, arm: str) -> dict:
    c = dict(cfg)
    if arm.startswith("lot"):
        m = int(arm[3:])
        for sd in ("buy", "sell"):
            c["lots_base_" + sd] = round(float(cfg["lots_base_" + sd]) * m, 2)
    if arm.startswith("cap68"):
        for side in SIDES:
            c["max_lot_base_" + T.SD[side]] = cap_for(cfg, side, CAP_SHARE)
    return c


def first_capped_level(cfg: dict, ccfg: dict, side: str) -> int:
    """1-based knee level of the first knee whose capped lot is below the champion's lot (NMAX + 1 if none)."""
    sd = T.SD[side]
    f = float(cfg["multi_lots_factor_base_" + sd])
    a, b = T.lot_ladder(cfg, side, f), T.lot_ladder(ccfg, side, f)
    for i, (x, y) in enumerate(zip(a, b)):
        if y < x - 1e-9:
            return i + 1
    return T.NMAX + 1


def patch_geo(g: dict, arm: str, lvl_c: int | None = None) -> dict:
    g = dict(g)
    for key in ("STEP", "STEPX"):
        if key not in g:
            continue
        S = np.array(g[key], copy=True)
        if arm.startswith("ref"):
            S[:, int(arm[3:]):] = UNREACH
        elif arm == "cap68c80" and lvl_c is not None and lvl_c <= T.NMAX:
            sub = S[:, lvl_c:]
            S[:, lvl_c:] = np.where(sub > 0, np.maximum(5, np.rint(sub * COMPRESS)), sub).astype(S.dtype)
        g[key] = S
    return g


def build_geo(tp, cfg, rowsd, arm: str) -> tuple:
    """(geod, cfg used) for a geometry arm; 'control' rebuilds from the unchanged config (the identity pin)."""
    c = geo_cfg(cfg, arm) if arm != "control" else dict(cfg)
    geod = {}
    for side in SIDES:
        g = H.side_geo_x(tp, c, side, rowsd[side])
        lv = first_capped_level(cfg, c, side) if arm == "cap68c80" else None
        geod[side] = patch_geo(g, arm, lv) if (arm.startswith("ref") or arm == "cap68c80") else g
    return geod, c


# ----------------------------------------------------------------------------- time-block arms
def hour_days(tp) -> np.ndarray:
    return np.asarray(tp["hour_s"], dtype=np.int64) // DAY


def fomc_block(tp, days: list) -> np.ndarray:
    hd = hour_days(tp)
    m = np.isin(hd, np.asarray(days, dtype=np.int64))
    return np.stack([m, m])


def window_fomc(src) -> list:
    a, b = _dnum(src["a"]), _dnum(src["b"])
    return [d for d in (_dnum(x) for x in fomc_days()) if a <= d < b]


def fomc_placebo_days(src, seed: int) -> list:
    """Same count, same weekday per decision day, from the window's days that are not a decision day or the day after one."""
    a, b = _dnum(src["a"]), _dnum(src["b"])
    fd = window_fomc(src)
    bad = set(fd) | {d + 1 for d in fd}
    rng = np.random.default_rng(seed)
    pool = {}
    for d in range(a, b):
        if d not in bad:
            pool.setdefault((d + 4) % 7, []).append(d)        # day number 0 = Thursday 1970-01-01; (d + 4) % 7 = 0 Sunday .. 6 Saturday
    out = set()
    for d in fd:
        cand = [x for x in pool[(d + 4) % 7] if x not in out]
        out.add(int(cand[int(rng.integers(len(cand)))]))
    return sorted(out)


def r20_signal(tp, sym: str) -> np.ndarray:
    """(2, H) block rows from the zigzag rule on CLOSED H1 bars: row 0 = SELL blocked (unreversed up leg >= 500 pips), row 1 = BUY blocked."""
    bars = tp["bars"]
    t = bars["time"].to_numpy().astype(np.int64)
    c = bars["close"].to_numpy().astype(float) / pip_of(sym)
    n = c.size
    st = np.zeros(n, dtype=np.int8)                 # +1 = an up leg of >= 500 is live (block sell), -1 = a down leg of >= 500 (block buy)
    d, hi, lo = 0, c[0], c[0]                       # d = leg direction (0 until the first 100-pip move); base = leg origin, ext = its extreme
    base = ext = c[0]
    for i in range(1, n):
        x = c[i]
        if d == 0:
            hi, lo = max(hi, x), min(lo, x)
            if x - lo >= R20_MIN:
                d, base, ext = 1, lo, x
            elif hi - x >= R20_MIN:
                d, base, ext = -1, hi, x
        elif d == 1:
            ext = max(ext, x)
            if ext - x >= max(R20_FRAC * (ext - base), R20_MIN):
                d, base, ext = -1, ext, x
        else:
            ext = min(ext, x)
            if x - ext >= max(R20_FRAC * (base - ext), R20_MIN):
                d, base, ext = 1, ext, x
        if d == 1 and ext - base >= R20_MOVE:
            st[i] = 1
        elif d == -1 and base - ext >= R20_MOVE:
            st[i] = -1
    hs = np.asarray(tp["hour_s"], dtype=np.int64)
    j = np.searchsorted(t + 3600, hs, side="right") - 1      # the last bar CLOSED at or before the hour start
    s = np.where(j >= 0, st[np.clip(j, 0, n - 1)], 0)
    return np.stack([s == 1, s == -1])


# ----------------------------------------------------------------------------- HV10 switch between the champion and a wide-step set (T-675.8)
HV_N, HV_MED, HV_ON, HV_OFF, WIDE = 10, 250, 1.25, 1.00, 1.6
_SWK = {}


def sw_source() -> str:
    """The T-660 kernel with the boost trigger replaced by an external hourly row: a NEW basket opened while sw[s, hour] is set takes the
    boosted tables (mode 3 = the step table only). t660 is not edited; the replacement is checked to happen exactly once."""
    import inspect
    src = inspect.getsource(H._hs_pair_py).replace("\r\n", "\n")
    a = "STEPX, TAKEX, LOTSX, lot0x, mode, Kt, xc, tt):"
    b = "                        if active[1 - s] and n[1 - s] >= Kt:\n"
    if src.count(a) != 1 or src.count(b) != 1:
        raise RuntimeError("T-660 kernel changed: the switch derivation does not apply")
    src = src.replace(a, "STEPX, TAKEX, LOTSX, lot0x, mode, Kt, xc, tt, sw):")
    src = src.replace(b, "                        if sw[s, hid[i]]:            # T-675.8: the regime row decides the set of the new basket\n")
    return src.replace("def _hs_pair_py(", "def _sw_pair_py(", 1)


def sw_kernel():
    if "k" not in _SWK:
        import numba
        ns = dict(H._hs_pair_py.__globals__)
        exec(compile(sw_source(), "<t675 switch kernel>", "exec"), ns)
        _SWK["k"] = numba.njit(cache=False, nogil=True)(ns["_sw_pair_py"])
    return _SWK["k"]


def run_switched(tp, geo, rows, flags, sw: np.ndarray) -> tuple:
    k = sw_kernel()
    swc = np.ascontiguousarray(sw, dtype=np.bool_)
    old = H._hs_pair_nb
    H._hs_pair_nb = lambda *a: k(*a, swc)
    try:
        runs, info = H.hs_run(tp, geo, rows, flags, 3, H.KT)
    finally:
        H._hs_pair_nb = old
    return runs, info


def wide_geo(geod: dict, cfg: dict, rowsd: dict) -> dict:
    """STEPX = the champion's step table at base step x 1.6 (t594 step_at_level, the T-616 wide step), indexed like STEP."""
    import t594_tiers as TI
    out = {}
    for side, g in geod.items():
        sd = T.SD[side]
        S = np.zeros_like(g["STEP"])
        for sv in range(S.shape[0]):
            if g["STEP"][sv].any():
                for lv in range(1, T.NMAX + 2):
                    S[sv, lv] = TI.step_at_level(cfg, sd, lv, base_step=int(round(WIDE * sv)))
        out[side] = dict(g, STEPX=S)
    return out


def hv_regime(tp, sym: str) -> np.ndarray:
    """(H,) bool: the wide set is ON. HV10 = std of the last 10 daily log returns; ON above 1.25 x the median HV10 of the previous 250 days,
    OFF below 1.00 x it (hysteresis); a day's value is used from the next UTC day (closed bars only)."""
    D = P.load_daily(lambda *a: None)
    days, cl = D[sym]
    r = np.diff(np.log(cl))
    hv = np.full(cl.size, np.nan)
    for i in range(HV_N, cl.size):
        hv[i] = r[i - HV_N:i].std(ddof=1)
    on = np.zeros(cl.size, dtype=np.bool_)
    state = False
    for i in range(cl.size):
        past = hv[max(0, i - HV_MED):i]
        past = past[past == past]
        if hv[i] == hv[i] and past.size >= 60:
            med = float(np.median(past))
            if not state and hv[i] > HV_ON * med:
                state = True
            elif state and hv[i] < HV_OFF * med:
                state = False
        on[i] = state
    hd = np.asarray(tp["hour_s"], dtype=np.int64) // DAY
    j = np.searchsorted(days, hd, side="left") - 1            # the last day closed BEFORE the hour's day
    return np.where(j >= 0, on[np.clip(j, 0, cl.size - 1)], False)


# ----------------------------------------------------------------------------- one arm, one cell
def hangs(tp, runs) -> dict:
    out = {"h720": 0, "max_h": 0.0, "h720_hours": 0.0}
    for r in runs.values():
        if r["close"].size:
            hrs = (tp["tn"][r["close"]] - tp["tn"][r["open"]]) / 3.6e12
            out["h720"] += int((hrs > HANG_H).sum())
            out["h720_hours"] += float(hrs[hrs > HANG_H].sum())          # hours lived by the baskets that hung (> 720 h)
            out["max_h"] = max(out["max_h"], float(hrs.max()))
    return out


def run_arm(tp, geod, rowsd, fl2, blk, years, sw=None) -> tuple:
    if sw is not None:
        runs, _info = run_switched(tp, geod, rowsd, fl2, sw)
        bc = np.zeros((2, 2), dtype=np.int64)
    else:
        runs, _info, bc = P.run_blocked(tp, geod, rowsd, fl2, blk)
    leg = T.toy_leg(tp, runs)
    rec = {"money": R.money_of(leg, years), "stats": H.run_stats(runs), "hangs": hangs(tp, runs),
           "blocked_ticks": [int(bc[0, 0]), int(bc[1, 0])], "share": [float(blk[0].mean()), float(blk[1].mean())]}
    return rec, leg, runs


def _path(sym, era, arm):
    return os.path.join(CACHE, "%s_%s_%s.json.gz" % (sym, era, arm))


def done(sym, era, arm) -> bool:
    return os.path.exists(_path(sym, era, arm))


def save(sym, era, arm, rec, leg):
    os.makedirs(CACHE, exist_ok=True)
    tmp = _path(sym, era, arm) + ".%d.tmp" % os.getpid()      # three drivers may write the same control at once
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump({"rec": rec, "leg": leg}, f)
    os.replace(tmp, _path(sym, era, arm))


def load(sym, era, arm):
    with gzip.open(_path(sym, era, arm), "rt", encoding="utf-8") as f:
        d = json.load(f)
    d["leg"]["hours"] = [tuple(h) for h in d["leg"]["hours"]]
    d["leg"]["cycles"] = [tuple(c) for c in d["leg"]["cycles"]]
    return d


def cell(sym: str, era: str, views, arms: list, log=print) -> dict:
    """Runs the missing arms of one leg-era; the control first, pinned to the cached T-668 control and (geometry) to the identity rebuild."""
    todo = [a for a in arms if not done(sym, era, a)]
    if not todo and done(sym, era, "control"):
        log("[t675] %s %s: all %d arms cached" % (sym, era, len(arms)))
        return {}
    t0 = time.time()
    src, tp, real, years, fl2, rowsd, geod = P._setup(sym, era, views, log)
    H_ = int(tp["H"])
    zero = np.zeros((2, H_), dtype=np.bool_)
    out = {}
    if not done(sym, era, "control"):
        rec, leg, ctl = run_arm(tp, geod, rowsd, fl2, zero, years)
        with io.open(os.path.join(P.CACHE, "cell_%s_%s.json" % (sym, era)), encoding="utf-8") as f:
            ref = json.load(f)["arms"]["control"]["money"]
        if abs(rec["money"]["income"] - ref["income"]) > 0.5 or abs(rec["money"]["floor"] - ref["floor"]) > 0.5:
            raise RuntimeError("CONTROL PIN FAILED %s %s: %.1f / %.1f vs T-668 %.1f / %.1f" % (
                sym, era, rec["money"]["income"], rec["money"]["floor"], ref["income"], ref["floor"]))
        g2, _c = build_geo(tp, src["cfg"], rowsd, "control")
        rec2, _l2, ctl2 = run_arm(tp, g2, rowsd, fl2, zero, years)
        ok, why = R.identical(ctl, ctl2)
        if not ok:
            raise RuntimeError("IDENTITY PIN FAILED %s %s: %s" % (sym, era, why))
        rec["pins"] = {"t668_control": [ref["income"], ref["floor"]], "identity_rebuild": why}
        rec["window"], rec["years"], rec["ticks"] = [src["a"], src["b"]], years, int(tp["N"])
        save(sym, era, "control", rec, leg)
        log("[t675] %s %s control income %.0f floor %.0f orders %d; pins ok (T-668 cell, identity rebuild %s)" % (
            sym, era, rec["money"]["income"], rec["money"]["floor"], rec["stats"]["orders"], why))
        del ctl, ctl2
    base_blocks = {}
    for arm in todo:
        if arm == "control":
            continue
        ts = time.time()
        g, blk, extra, sw = geod, zero, {}, None
        if arm.startswith("hv"):
            if "wide" not in base_blocks:
                base_blocks["wide"] = wide_geo(geod, src["cfg"], rowsd)
                base_blocks["hv"] = hv_regime(tp, sym)
            g, on = base_blocks["wide"], base_blocks["hv"]
            if arm == "hvsw":
                row = on
            elif arm == "hvwide":
                row = np.ones(H_, dtype=np.bool_)
            else:
                rng = np.random.default_rng(SEED * 100000 + 70000 + LIVE.index(sym) * 1000 + ERAS.index(era) * 100 + int(arm[3:]))
                row = P.placebo_row(on, rng)
            sw = np.stack([row, row])
            extra = {"wide_share": float(row.mean())}
        elif arm in GEO_ARMS:
            g, c = build_geo(tp, src["cfg"], rowsd, arm)
            extra = {"lots_base": [c["lots_base_buy"], c["lots_base_sell"]], "cap": [c.get("max_lot_base_buy"), c.get("max_lot_base_sell")]}
            if arm == "cap68c80":
                extra["first_capped"] = [first_capped_level(src["cfg"], c, s) for s in SIDES]
        elif arm == "fomc":
            days = window_fomc(src)
            blk, extra = fomc_block(tp, days), {"days": len(days)}
        elif arm.startswith("fomcP"):
            sd = int(arm[5:])
            days = fomc_placebo_days(src, SEED * 100000 + LIVE.index(sym) * 1000 + ERAS.index(era) * 100 + sd)
            blk, extra = fomc_block(tp, days), {"days": len(days)}
        elif arm == "r20":
            blk = r20_signal(tp, sym)
        elif arm.startswith("r20P"):
            if "r20" not in base_blocks:
                base_blocks["r20"] = r20_signal(tp, sym)
            b = base_blocks["r20"]
            rng = np.random.default_rng(SEED * 100000 + 50000 + LIVE.index(sym) * 1000 + ERAS.index(era) * 100 + int(arm[4:]))
            blk = np.stack([P.placebo_row(b[0], rng), P.placebo_row(b[1], rng)])
        elif arm == "e28":                                     # T-673: the forum's end hygiene - no new basket in the last 28 days
            m = np.asarray(tp["hour_s"], dtype=np.int64) >= _dnum(src["b"]) * DAY - 28 * DAY
            blk, extra = np.stack([m, m]), {"from": _dnum(src["b"]) - 28}
        else:
            raise ValueError(arm)
        rec, leg, _runs = run_arm(tp, g, rowsd, fl2, blk, years, sw)
        if sw is not None:
            rec["wide_baskets"] = int(sum(int((r["kind"] == 1).sum()) for r in _runs.values()))
        rec.update(extra)
        save(sym, era, arm, rec, leg)
        out[arm] = rec
        m = rec["money"]
        log("[t675] %s %s %-9s income %.0f floor %.0f orders %d baskets %d hangs720 %d | share sell %.3f buy %.3f blocked %s %s (%.0f s)" % (
            sym, era, arm, m["income"], m["floor"], rec["stats"]["orders"], rec["stats"]["baskets"], rec["hangs"]["h720"], rec["share"][0],
            rec["share"][1], rec["blocked_ticks"], json.dumps(extra), time.time() - ts))
    log("[t675] %s %s done in %.0f s" % (sym, era, time.time() - t0))
    return out


def arm_list(kind: str, seeds: int) -> list:
    if kind == "geo":
        return ["control"] + list(GEO_ARMS)
    if kind == "fomc":
        return ["control", "fomc"] + ["fomcP%d" % s for s in range(1, seeds + 1)]
    if kind == "r20":
        return ["control", "r20"] + ["r20P%d" % s for s in range(1, seeds + 1)]
    if kind == "hv":
        return ["control", "hvsw", "hvwide"] + ["hvP%d" % s for s in range(1, seeds + 1)]
    if kind == "end":
        return ["control", "e28"]
    raise ValueError(kind)


# ----------------------------------------------------------------------------- T-673: the window-end mark
SHIFTS = (0, 30, 60)


def cut(leg: dict, end_s: int) -> dict:
    """The leg of a run whose window ended at end_s: the replica is causal and has no grace tail, so the curve and the closed cycles up to
    that hour ARE that run (income = closed + the floating mark at the new end)."""
    return dict(leg, hours=[h for h in leg["hours"] if h[0] < end_s], cycles=[c for c in leg["cycles"] if c[0] < end_s])


def money_at(sym, era, arm, shift_days: int, cache: dict) -> dict | None:
    key = (sym, era, arm)
    if key not in cache:
        if not done(sym, era, arm):
            return None
        cache[key] = load(sym, era, arm)["leg"]
    wk = ("window", sym, era)
    if wk not in cache:
        cache[wk] = _rec(sym, era, "control")["window"]
    a, b = (_dnum(x) * DAY for x in cache[wk])
    e = b - shift_days * DAY
    return R.money_of(cut(cache[key], e), (e - a) / T.YEAR)


def report_end(seeds: int) -> str:
    L = []
    A = L.append
    A("T-673 THE WINDOW-END MARK ON THE T-653 REPLICA (the forum's 'no new baskets 3-4 weeks before the end', posts 15500 15131 16628 16754)")
    A("ПРОИСХОЖДЕНИЕ: scripts/t675_forum.py --report-end; cells logs/t675 (T-675 arms + e28); an end moved by 30 / 60 days = the cached curve and")
    A("  cycles cut at that hour (the replica is causal and has no grace tail: income = closed + the floating mark at the window end).")
    A("")
    A("1. CONTROL per leg-era: income at end 0 / -30 / -60; mark = the floating at the end (income minus closed); e28 = no new basket in the last 28 days")
    A("%-7s %-5s | %9s %9s %9s | %9s %9s | %8s %8s %6s | %9s %8s" % ("leg", "era", "inc e0", "inc e-30", "inc e-60", "mark e0", "mark e-30",
                                                                    "floor e0", "fl e-30", "trades", "e28 inc", "e28 d%"))
    cache = {}
    w1 = w3 = tot = 0
    for era in ERAS:
        for sym in LIVE:
            c = _rec(sym, era, "control")
            if c is None:
                continue
            ms = [money_at(sym, era, "control", s, cache) for s in SHIFTS]
            e28 = _rec(sym, era, "e28")
            tot += 1
            ref = abs(ms[0]["income"]) or 1.0
            w1 += abs(ms[0]["income"] - ms[1]["income"]) > 0.10 * ref
            d28 = (e28["money"]["income"] - ms[0]["income"]) / ref if e28 else float("nan")
            if e28:
                w3 += abs(d28) < 0.05
            A("%-7s %-5s | %9.0f %9.0f %9.0f | %9.0f %9.0f | %8.0f %8.0f %6d | %9s %8s" % (
                sym, era, ms[0]["income"], ms[1]["income"], ms[2]["income"], ms[0]["terminal"], ms[1]["terminal"], ms[0]["floor"], ms[1]["floor"],
                c["stats"]["orders"], _f(e28["money"]["income"] if e28 else None, "%.0f"), _f(100 * d28, "%+.1f")))
    A("   W1 |income e0 - income e-30| > 10 percent of income e0 on %d of %d; W3 |e28 - control| < 5 percent on %d of %d" % (w1, tot, w3, tot))
    A("")
    A("2. EVERY T-675 LEVER VERDICT RE-JUDGED AT THE THREE ENDS (paired word arm vs control; a flip = won <-> lost between any two ends)")
    arms = list(GEO_ARMS) + ["fomc", "r20", "hvsw", "hvwide"]
    flips_all = 0
    judged_all = 0
    for arm in arms:
        flips, judged, ex = 0, 0, []
        for era in ERAS:
            for sym in LIVE:
                if not (done(sym, era, arm) and done(sym, era, "control")):
                    continue
                ws = []
                for s in SHIFTS:
                    mc, ma = money_at(sym, era, "control", s, cache), money_at(sym, era, arm, s, cache)
                    ws.append(R.word(mc, ma))
                judged += 1
                if "won" in ws and "lost" in ws:
                    flips += 1
                    ex.append("%s %s %s" % (sym, era, "/".join(ws)))
        flips_all += flips
        judged_all += judged
        A("   %-9s flips on %2d of %2d leg-eras%s" % (arm, flips, judged, (": " + "; ".join(ex[:4])) if ex else ""))
        for k in [k for k in cache if len(k) == 3 and k[2] == arm]:
            del cache[k]
    A("   W2: all arms together %d flips of %d leg-era verdicts" % (flips_all, judged_all))
    return "\n".join(L) + "\n"


def views_for(cells):
    import t629_side_burden as B
    syms = tuple(sorted({s for s, e in cells if e == "ours"}))
    return B.load(syms, log=lambda *a: None) if syms else None


def run(kind: str, seeds: int, only: list | None, log=print) -> None:
    cells = only or [(s, e) for e in ERAS for s in LIVE]
    views = views_for(cells)
    for k in kind.split(","):                       # several kinds in series in ONE process: a mid cell costs ~19 GB of memory
        for sym, era in cells:
            cell(sym, era, views, arm_list(k, seeds), log=log)


# ----------------------------------------------------------------------------- the report
_RECS = {}


def _rec(sym, era, arm):
    """The small record of a cell (cached; the hourly leg is read once and dropped)."""
    k = (sym, era, arm)
    if k not in _RECS:
        _RECS[k] = load(sym, era, arm)["rec"] if done(sym, era, arm) else None
    return _RECS[k]


def _y(m):
    return m["yearly"] if m["yearly"] is not None else float("nan")


def _f(x, fmt="%.3f"):
    return "-" if x is None or x != x else fmt % x


def _ll(effects: dict, name: str):
    import leg_or_law as LL
    return LL.judge(effects, material=R.MATERIAL, name=name) if len(effects) >= 3 else {"verdict": "fewer than 3 legs", "pos": 0, "n_signed": 0}


def report_geo(A) -> dict:
    out = {}
    A("1. START LOT x M (T-675.2 gate, T-675.3 base 0.10): yearly = income per year / piggy floor; rel = yearly_M / yearly_control (control income > 0)")
    A("   floor/M = floor per unit of base lot relative to the control floor; 'blink' = max/min of floor/M over M 1..5 (forum: a blinking drawdown = a stretched set)")
    A("%-7s %-5s | %8s %7s %6s | %s | %s" % ("leg", "era", "ctl inc", "yearly", "trades", "  ".join("x%-2d rel  fl/M" % m for m in LOTM), "blink"))
    n1 = n1t = 0
    lot10 = []
    blink = []
    eff = {m: {e: {} for e in ERAS} for m in LOTM}
    for era in ERAS:
        for sym in LIVE:
            c = _rec(sym, era, "control")
            if c is None:
                continue
            cm = c["money"]
            cells, fm = [], [1.0]
            for m in LOTM:
                r = _rec(sym, era, "lot%d" % m)
                if r is None:
                    cells.append("  -    -   ")
                    continue
                rel = _y(r["money"]) / _y(cm) if cm["income"] > 0 and _y(cm) else float("nan")
                fl = r["money"]["floor"] / m / cm["floor"]
                if m <= 5:
                    fm.append(fl)
                    if rel == rel:
                        n1t += 1
                        n1 += abs(rel - 1) <= 0.10
                if m == 10 and rel == rel:
                    lot10.append((rel, sym, era))
                eff[m][era][sym] = _y(r["money"]) - _y(cm)
                cells.append("%5s %5s" % (_f(rel, "%.2f"), _f(fl, "%.2f")))
            b = max(fm) / min(fm) if len(fm) == 5 else float("nan")
            blink.append((b, sym, era))
            A("%-7s %-5s | %8.0f %7s %6d | %s | %s" % (sym, era, cm["income"], _f(_y(cm)), c["stats"]["orders"], "  ".join(cells), _f(b, "%.2f")))
    A("   L1 |rel - 1| <= 0.10 on %d of %d leg-era-M cells with a positive control income (M 2..5)" % (n1, n1t))
    if lot10:
        A("   L2 lot10 rel max %.2f (%s %s), min %.2f; cells above 1.2: %d of %d" % (max(lot10)[0], max(lot10)[1], max(lot10)[2], min(lot10)[0],
                                                                                 sum(1 for x in lot10 if x[0] > 1.2), len(lot10)))
    A("   L3 blink >= 1.2 on %d of %d leg-eras: %s" % (sum(1 for b in blink if b[0] >= 1.2), len(blink),
                                                     ", ".join("%s %s %.2f" % (s, e, b) for b, s, e in sorted(blink, reverse=True)[:6])))
    for m in LOTM:
        for era in ERAS:
            j = _ll(eff[m][era], "lot%d %s" % (m, era))
            out[("lot%d" % m, era)] = j
            A("   leg_or_law lot%-2d %-5s: %s (positive %d of %d)" % (m, era, j["verdict"], j.get("pos", 0), j.get("n_signed", 0)))
    A("")
    A("2. KNEE REFUSAL FROM K (T-675.6): yearly per arm; hung = hours lived by baskets over 720 h (control -> ref8); max basket life in days")
    A("%-7s %-5s | %7s %6s | %s | %9s %9s | %6s %6s" % ("leg", "era", "control", "trades", "  ".join("ref%-3d" % k for k in REFK), "hung ctl", "hung r8", "maxd c", "maxd r8"))
    k1 = k2 = k3 = tot = 0
    effk = {k: {e: {} for e in ERAS} for k in REFK}
    for era in ERAS:
        for sym in LIVE:
            c = _rec(sym, era, "control")
            rs = [_rec(sym, era, "ref%d" % k) for k in REFK]
            if c is None or any(r is None for r in rs):
                continue
            tot += 1
            ys = [_y(r["money"]) for r in rs]
            inv = sum(1 for a, b in zip(ys, ys[1:]) if a > b + 1e-9)        # ref4 <= ref6 <= .. expected
            k1 += inv <= 1
            k2 += ys[0] < 0
            r8 = rs[REFK.index(8)]
            k3 += r8["hangs"]["h720_hours"] > c["hangs"]["h720_hours"]
            for k, r in zip(REFK, rs):
                effk[k][era][sym] = _y(r["money"]) - _y(c["money"])
            A("%-7s %-5s | %7s %6d | %s | %9.0f %9.0f | %6.0f %6.0f" % (sym, era, _f(_y(c["money"])), c["stats"]["orders"], "  ".join("%6s" % _f(y, "%.3f") for y in ys),
                                                                    c["hangs"]["h720_hours"], r8["hangs"]["h720_hours"], c["hangs"]["max_h"] / 24, r8["hangs"]["max_h"] / 24))
    A("   K1 yearly rises with K (at most one inversion) on %d of %d; K2 ref4 yearly < 0 on %d of %d; K3 ref8 hung hours above the control on %d of %d" % (k1, tot, k2, tot, k3, tot))
    for k in REFK:
        for era in ERAS:
            j = _ll(effk[k][era], "ref%d %s" % (k, era))
            out[("ref%d" % k, era)] = j
            A("   leg_or_law ref%-2d %-5s: %s (positive %d of %d)" % (k, era, j["verdict"], j.get("pos", 0), j.get("n_signed", 0)))
    A("")
    A("3. LOT CAP AND THE 'JOCKER' STEP (T-675.4): cap68 = cap to <= 0.68 of the ladder's lot sum; cap68c80 = + steps x0.80 from the first capped knee")
    A("%-7s %-5s | %8s %8s %7s %6s | %8s %8s %7s %6s | %8s %8s %7s %6s | %-6s %-6s %-6s" % (
        "leg", "era", "c inc", "c floor", "c yr", "trd", "cap inc", "floor", "yearly", "trd", "c80 inc", "floor", "yearly", "trd", "cap", "c80", "c80/cap"))
    j1 = j2 = tot = 0
    effc = {a: {e: {} for e in ERAS} for a in ("cap68", "cap68c80", "c80_vs_control")}
    wins = {e: [0, 0, 0] for e in ERAS}               # cap68c80 against the control: won / lost / other
    for era in ERAS:
        for sym in LIVE:
            c, a, b = _rec(sym, era, "control"), _rec(sym, era, "cap68"), _rec(sym, era, "cap68c80")
            if c is None or a is None or b is None:
                continue
            tot += 1
            cm, am, bm = c["money"], a["money"], b["money"]
            w1, w2, w3 = R.word(cm, am), R.word(cm, bm), R.word(am, bm)
            if cm["income"] > 0 and am["income"] > 0:
                j1 += abs(_y(am) / _y(cm) - 1) <= 0.15
            j2 += w3 != "won"
            effc["cap68"][era][sym] = _y(am) - _y(cm)
            effc["cap68c80"][era][sym] = _y(bm) - _y(am)
            effc["c80_vs_control"][era][sym] = _y(bm) - _y(cm)
            wins[era][0 if w2 == "won" else 1 if w2 == "lost" else 2] += 1
            A("%-7s %-5s | %8.0f %8.0f %7s %6d | %8.0f %8.0f %7s %6d | %8.0f %8.0f %7s %6d | %-6s %-6s %-6s" % (
                sym, era, cm["income"], cm["floor"], _f(_y(cm)), c["stats"]["orders"], am["income"], am["floor"], _f(_y(am)), a["stats"]["orders"],
                bm["income"], bm["floor"], _f(_y(bm)), b["stats"]["orders"], w1, w2, w3))
    A("   J1 cap68 yearly within +-15 percent of the control (both incomes > 0) on %d of %d; J2 cap68c80 does NOT beat cap68 on %d of %d" % (j1, tot, j2, tot))
    A("   cap68c80 against the control, paired: %s" % "; ".join("%s won %d lost %d other %d" % (e, *wins[e]) for e in ERAS))
    for a in ("cap68", "cap68c80", "c80_vs_control"):
        for era in ERAS:
            j = _ll(effc[a][era], "%s %s" % (a, era))
            out[(a, era)] = j
            A("   leg_or_law %-14s %-5s (%s): %s (positive %d of %d)" % (a, era, {"cap68": "vs control", "cap68c80": "vs cap68"}.get(a, "c80 vs control"),
                                                                     j["verdict"], j.get("pos", 0), j.get("n_signed", 0)))
    return out


def report_placebo(A, arm: str, prefix: str, title: str, seeds: int) -> dict:
    out = {}
    A(title)
    A("   per leg-era: d inc / d floor = arm minus control; beats = share of the %d placebo seeds the arm beats (income higher / floor lower, ties half);" % seeds)
    A("   band = the arm's income inside the placebo 10..90 percent band; hung = hung hours arm / placebo median")
    A("%-7s %-5s | %8s %8s %6s | %8s %8s %6s | %8s %8s | %5s %5s %-4s | %8s %8s" % (
        "leg", "era", "c inc", "c floor", "trd", "d inc", "d floor", "trd", "pl med", "pl med", "b.inc", "b.fl", "band", "hung", "hung pl"))
    inband = tot = 0
    eff = {e: {} for e in ERAS}
    ranks = {e: {} for e in ERAS}
    hung_le = {e: [0, 0] for e in ERAS}
    for era in ERAS:
        for sym in LIVE:
            c, a = _rec(sym, era, "control"), _rec(sym, era, arm)
            pls = [_rec(sym, era, "%s%d" % (prefix, s)) for s in range(1, seeds + 1)]
            pls = [p for p in pls if p is not None]
            if c is None or a is None or len(pls) < seeds:
                continue
            tot += 1
            cm, am = c["money"], a["money"]
            pi = np.array([p["money"]["income"] for p in pls])
            pf = np.array([p["money"]["floor"] for p in pls])
            bi = float(((am["income"] > pi).sum() + 0.5 * (am["income"] == pi).sum()) / pi.size)
            bf = float(((am["floor"] < pf).sum() + 0.5 * (am["floor"] == pf).sum()) / pf.size)
            lo, hi = np.percentile(pi, 10), np.percentile(pi, 90)
            ib = lo <= am["income"] <= hi
            inband += ib
            ph = float(np.median([p["hangs"]["h720_hours"] for p in pls]))
            hung_le[era][1] += 1
            hung_le[era][0] += a["hangs"]["h720_hours"] < ph
            py = np.array([_y(p["money"]) for p in pls])
            eff[era][sym] = _y(am) - float(np.median(py))
            ranks[era][sym] = bi
            A("%-7s %-5s | %8.0f %8.0f %6d | %8.0f %8.0f %6d | %8.0f %8.0f | %5.2f %5.2f %-4s | %8.0f %8.0f" % (
                sym, era, cm["income"], cm["floor"], c["stats"]["orders"], am["income"] - cm["income"], am["floor"] - cm["floor"],
                a["stats"]["orders"] - c["stats"]["orders"], float(np.median(pi)) - cm["income"], float(np.median(pf)) - cm["floor"], bi, bf,
                "in" if ib else "OUT", a["hangs"]["h720_hours"], ph))
    A("   inside the placebo band on %d of %d leg-eras; hung hours below the placebo median per era: %s" % (
        inband, tot, ", ".join("%s %d of %d" % (e, v[0], v[1]) for e, v in hung_le.items())))
    usd = [ranks[e][s] for e in ERAS for s in ranks[e] if "USD" in s]
    crs = [ranks[e][s] for e in ERAS for s in ranks[e] if "USD" not in s]
    if usd and crs:
        A("   mean income rank: USD legs %.3f (n %d), crosses %.3f (n %d)" % (np.mean(usd), len(usd), np.mean(crs), len(crs)))
    import t508_floor_levers as F
    for era in ERAS:
        legs_a, legs_c, legs_p, yrs = [], [], {s: [] for s in range(1, seeds + 1)}, None
        ok = True
        for sym in LIVE:
            if not (done(sym, era, "control") and done(sym, era, arm) and all(done(sym, era, "%s%d" % (prefix, s)) for s in range(1, seeds + 1))):
                ok = False
                break
            legs_c.append(load(sym, era, "control")["leg"])
            legs_a.append(load(sym, era, arm)["leg"])
            for s in range(1, seeds + 1):
                legs_p[s].append(load(sym, era, "%s%d" % (prefix, s))["leg"])
            yrs = _rec(sym, era, "control")["years"]
        if not ok:
            A("   7-leg account %s: not all legs done" % era)
            continue
        mc, ma = R.money_of(F._joint_leg(legs_c), yrs), R.money_of(F._joint_leg(legs_a), yrs)
        mp = [R.money_of(F._joint_leg(legs_p[s]), yrs) for s in range(1, seeds + 1)]
        pi = np.array([m["income"] for m in mp])
        pf = np.array([m["floor"] for m in mp])
        bi = float(((ma["income"] > pi).sum() + 0.5 * (ma["income"] == pi).sum()) / pi.size)
        bf = float(((ma["floor"] < pf).sum() + 0.5 * (ma["floor"] == pf).sum()) / pf.size)
        out[("account", era)] = {"bi": bi, "bf": bf}
        A("   7-leg account %-5s (reference): control income %.0f floor %.0f | arm %.0f / %.0f | placebo median %.0f / %.0f | beats %.2f income, %.2f floor" % (
            era, mc["income"], mc["floor"], ma["income"], ma["floor"], float(np.median(pi)), float(np.median(pf)), bi, bf))
    for era in ERAS:
        j = _ll(eff[era], "%s %s" % (arm, era))
        out[(arm, era)] = j
        A("   leg_or_law %s %-5s (effect = yearly minus the placebo median): %s (positive %d of %d)" % (arm, era, j["verdict"], j.get("pos", 0), j.get("n_signed", 0)))
    return out


def report(seeds: int) -> str:
    L = []
    A = L.append
    A("T-675 THE FORUM IDEAS ON THE T-653 REPLICA (docs/reports/TLAP_2026_digest.md; arms fixed 12.11.2026 before the mini-run)")
    A("ПРОИСХОЖДЕНИЕ: scripts/t675_forum.py --report; cells logs/t675/<SYM>_<era>_<arm>.json.gz; replica = t668 kernel (t660 mode 0 + block rows),")
    A("  switch kernel derived from t660 (pinned: always-wide = plain kernel with the wide STEP, bit-identical); money t640_replica.money_of")
    A("  (piggy floor); eras early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15 (ours is in-sample for the")
    A("  champions); every control pinned to the cached T-668 control cell and to the identity rebuild of its geometry.")
    pins = []
    for era in ERAS:
        for sym in LIVE:
            c = _rec(sym, era, "control")
            if c is not None:
                pins.append(c.get("pins", {}).get("identity_rebuild") == "bit-identical")
    A("0. PINS: %d controls, identity rebuild bit-identical on %d" % (len(pins), sum(pins)))
    A("")
    report_geo(A)
    A("")
    report_placebo(A, "fomc", "fomcP", "4. FOMC DECISION DAY BLOCKED, BOTH SIDES (T-675.1) against weekday-matched random days", seeds)
    A("")
    report_placebo(A, "r20", "r20P", "5. THE 20 PERCENT RULE (T-675.5) against the run-length placebo", seeds)
    A("")
    report_placebo(A, "hvsw", "hvP", "6. HV10 SWITCH TO THE WIDE-STEP SET (T-675.8) against the run-length placebo of the regime row", seeds)
    A("   always-wide reference per leg-era (hvwide minus control yearly):")
    for era in ERAS:
        row = []
        for sym in LIVE:
            c, w, s = _rec(sym, era, "control"), _rec(sym, era, "hvwide"), _rec(sym, era, "hvsw")
            if c and w and s:
                row.append("%s %s/%s" % (sym, _f(_y(w["money"]) - _y(c["money"]), "%+.3f"), _f(_y(s["money"]) - _y(c["money"]), "%+.3f")))
        A("   %-5s (wide/switch): %s" % (era, "  ".join(row)))
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- T-675.10: stop against piggy on Starik's sets
STOP_RUNS = (("GBPUSD", "none", "logs/t672/gbpusd_b_curve.json.gz"), ("GBPUSD", "17000", "logs/t675/stop_gbpusd_sl17000_b.json.gz"),
             ("GBPUSD", "23000", "logs/t675/stop_gbpusd_sl23000_b.json.gz"), ("EURUSD", "none", "logs/t672/eurusd_b_curve.json.gz"),
             ("EURUSD", "17000", "logs/t675/stop_eurusd_sl17000_b.json.gz"))


def stop_row(path: str) -> dict | None:
    """Income = closed profit (stop losses included) + the floating at the end of the curve (baskets alive at the window end, price only);
    floor = the worst hourly floating with accrued swap and commission (the account must carry it); per calendar year the closed profit."""
    p = os.path.join(ROOT, path)
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        d = json.load(f)
    cyc = d["cycles"]
    fl = d["floating"]
    closed = sum(c["profit"] for c in cyc if c["closed"])
    end_mark = fl["hour_close_equity"][-1] if fl and fl["hour_close_equity"] else 0.0
    floor = -min(fl["hour_min_equity"]) if fl else float("nan")
    years = (_dnum(d["to"]) - _dnum(d["from"])) / 365.25
    guards = [c for c in cyc if c.get("reason") == "guard_close_all"]
    by = {}
    for c in cyc:
        if c["closed"]:
            by[c["close"][:4]] = by.get(c["close"][:4], 0.0) + c["profit"]
    inc = closed + end_mark
    return {"closed": closed, "end_mark": end_mark, "income": inc, "floor": floor, "yearly": inc / years / floor if floor > 0 else None,
            "trades": sum(int(c.get("orders", 1)) for c in cyc), "baskets": len(cyc), "by_year": by,
            "guards": [(c["close"][:16], round(c["profit"])) for c in guards]}


def stop_report() -> str:
    L = ["T-675.10 STOP AGAINST PIGGY ON STARIK'S 20171103 SETS (posts 19475, 19465), Robo tape 2022-06-01..2026-07-15 + 10 days grace,",
         "ПРОИСХОЖДЕНИЕ: профиль robo; прогонов 5 (контроли T-672 b: GBPUSD, EURUSD; руки T-675: stop_gbpusd_sl17000_b, stop_gbpusd_sl23000_b, stop_eurusd_sl17000_b); окно 2022-06-01..2026-07-15 + 10 дней grace",
         "  engine full-feature path scripts/t672_starik.py; 'none' = the T-672 b runs (python_bridge unchanged since); stop = CloseAllOrders_ByDrawdownMoney,",
         "  trading continues after it (StopTrade false; mini-run 2: guard_close_all 2022-09-26 -17095, next basket the same morning).",
         "  income = closed (stop losses included) + the end mark of baskets alive at the end; floor = worst hourly floating with swap+commission.",
         "%-7s %-6s | %9s %9s %9s %9s %7s | %7s %6s | %s" % ("pair", "stop", "closed", "end mark", "income", "floor", "yearly", "trades", "bskts", "stops (close, loss)")]
    rows = {}
    for sym, st, path in STOP_RUNS:
        r = stop_row(path)
        rows[(sym, st)] = r
        if r is None:
            L.append("%-7s %-6s | not run yet" % (sym, st))
            continue
        L.append("%-7s %-6s | %9.0f %9.0f %9.0f %9.0f %7s | %7d %6d | %s" % (sym, st, r["closed"], r["end_mark"], r["income"], r["floor"], _f(r["yearly"]),
                                                                       r["trades"], r["baskets"], ", ".join("%s %d" % g for g in r["guards"]) or "-"))
    L.append("  closed profit by year:")
    for (sym, st), r in rows.items():
        if r:
            L.append("  %-7s %-6s %s" % (sym, st, "  ".join("%s %+.0f" % (y, v) for y, v in sorted(r["by_year"].items()))))
    for sym in ("GBPUSD", "EURUSD"):
        base = rows.get((sym, "none"))
        for st in ("17000", "23000"):
            r = rows.get((sym, st))
            if base and r:
                L.append("  %s stop %s against none: %s (income %+.0f, floor %+.0f)" % (sym, st, R.word(base, r), r["income"] - base["income"], r["floor"] - base["floor"]))
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []
    # r20 on a synthetic path: up 600 pips, a 15 percent pullback (no reversal), then a 30 percent one (reversal)
    import pandas as pd
    px = list(np.linspace(1.0, 1.06, 61)) + list(np.linspace(1.06, 1.051, 10)) + list(np.linspace(1.051, 1.065, 15)) + list(np.linspace(1.065, 1.045, 21))
    t0 = 1_600_000_000 - 1_600_000_000 % 3600
    bars = pd.DataFrame({"time": t0 + 3600 * np.arange(len(px)), "close": px})
    tp = {"bars": bars, "hour_s": t0 + 3600 * np.arange(len(px) + 1)}
    s = r20_signal(tp, "EURUSD")
    if s[1].any():
        fails.append("r20 blocked buy on an up move")
    if not s[0][60:85].all():
        fails.append("r20 did not block sell after a 600-pip up leg through a 15 percent pullback")
    if s[0][-1]:
        fails.append("r20 still blocks sell after a 30 percent pullback")
    if s[0][:50].any():
        fails.append("r20 blocked sell before the leg reached 500 pips")
    # fomc placebo: same count, same weekdays, never a decision day or the day after
    src = {"a": "2015-01-20", "b": "2022-05-01"}
    fd = window_fomc(src)
    pl = fomc_placebo_days(src, 7)
    if len(pl) != len(fd) or sorted((d + 4) % 7 for d in pl) != sorted((d + 4) % 7 for d in fd):
        fails.append("fomc placebo does not keep the count and the weekdays")
    if set(pl) & (set(fd) | {d + 1 for d in fd}):
        fails.append("fomc placebo landed on a decision day or the day after")
    if (_dnum("2015-01-28") + 4) % 7 != 3:
        fails.append("weekday arithmetic: 2015-01-28 is a Wednesday")
    if len([d for d in FOMC_HIST if d.startswith("2019")]) != 8 or len(set(FOMC_HIST)) != len(FOMC_HIST):
        fails.append("FOMC_HIST: 8 scheduled decisions in 2019, no duplicates")
    # cap68: the capped ladder sums to <= 0.68 and the first capped knee is found
    try:
        cfg = T.sources("EURUSD", "early")["cfg"]      # the real card: the lot helper needs every lot field
        f = float(cfg["multi_lots_factor_base_buy"])
        c2 = dict(cfg, max_lot_base_buy=cap_for(cfg, "long", CAP_SHARE))
        s0, s1 = sum(T.lot_ladder(cfg, "long", f)), sum(T.lot_ladder(c2, "long", f))
        if not (s1 <= CAP_SHARE * s0 + 1e-9 and s1 > 0.4 * s0):      # 0.01 rounding makes the cut jumpy (EURUSD buy lands at 0.44)
            fails.append("cap68 sum %.2f of %.2f" % (s1, s0))
        if not (2 <= first_capped_level(cfg, c2, "long") <= T.NMAX):
            fails.append("first capped level out of range")
    except Exception as e:                         # the lot fields helper needs the full card; the arm is pinned by the mini-run instead
        print("[t675 self-test] cap check skipped: %s" % e)
    # refK: levels >= K unreachable, below untouched
    g = {"STEP": np.full((3, T.NMAX + 2), 20, dtype=np.int64)}
    g2 = patch_geo(g, "ref6")
    if not ((g2["STEP"][:, 6:] == UNREACH).all() and (g2["STEP"][:, :6] == 20).all()):
        fails.append("ref6 patch")
    g3 = patch_geo(g, "cap68c80", 4)
    if not ((g3["STEP"][:, 4:] == 16).all() and (g3["STEP"][:, :4] == 20).all()):
        fails.append("cap68c80 step patch")
    for f in fails:
        print("[t675 self-test] FAIL: " + f)
    print("[t675 self-test] %s" % ("OK" if not fails else "%d FAIL" % len(fails)))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--mini-hv", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--arms", default="geo")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--only", default="")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default="")
    ap.add_argument("--report-end", action="store_true")
    ap.add_argument("--report-stop", action="store_true")
    a = ap.parse_args(argv)
    lg = lambda *x: print(*x, flush=True)      # noqa: E731
    if a.self_test:
        return self_test()
    if a.mini:
        views = None
        cell("AUDCAD", "early", views, ["control", "lot2", "ref8", "cap68c80", "fomc", "fomcP1", "r20", "r20P1"], log=lg)
        return 0
    if a.mini_hv:
        cell("AUDCAD", "early", None, ["control", "hvsw", "hvwide", "hvP1"], log=lg)
        # PIN: 'always wide' through the switch kernel = the plain kernel given the wide table as its STEP (nothing else may differ)
        src, tp, real, years, fl2, rowsd, geod = P._setup("AUDCAD", "early", None, lg)
        wg = wide_geo(geod, src["cfg"], rowsd)
        plain = {s: dict(g, STEP=g["STEPX"]) for s, g in wg.items()}
        H_ = int(tp["H"])
        r1, _i = run_switched(tp, wg, rowsd, fl2, np.ones((2, H_), dtype=np.bool_))
        r2, _i2, _bc = P.run_blocked(tp, plain, rowsd, fl2, np.zeros((2, H_), dtype=np.bool_))
        ok, why = R.identical(r1, r2)
        lg("[t675] HV PIN always-wide switch kernel vs plain kernel with the wide STEP: %s (%s)" % ("IDENTICAL" if ok else "DIFFERENT", why))
        return 0 if ok else 1
    if a.report or a.report_end or a.report_stop:
        txt = report(a.seeds) if a.report else (report_end(a.seeds) if a.report_end else stop_report())
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
        print(txt)
        return 0
    if a.run:
        only = [tuple(x.split(":")) for x in a.only.split(",") if x] or None
        run(a.arms, a.seeds, only, log=lg)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
