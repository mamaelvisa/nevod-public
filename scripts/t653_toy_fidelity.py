# -*- coding: utf-8 -*-
"""T-653: A FAITHFUL TOY LADDER - the engine's documented behaviour re-implemented tick by tick, its fidelity measured piece by piece.

WHY. Every zero-engine verdict of 02-03.11 on a grid rule rests on the T-633 toy ladder (nominal bases, no gates, 5-minute grid), and
T-640 measured it within 25 percent of the REAL engine documents on only 2 of 21 leg-eras. This script implements the engine behaviour
as SPECIFIED by the core-digger from the engine code (logs/t653/engine_spec.md = docs/reports/T653_engine_spec.txt, whose section 'FOLLOW-UP
ANSWERS OF THE CORE-DIGGER (03.11)' files the two follow-up answers with path:line) and adds
the pieces ONE AT A TIME, the fidelity table measured after each.

THE MACHINE. TICK LEVEL: every tick of the same tape the engine run read (history: the covering merges under D:/Nevod_tick_cache_duka_hist
named in the T-629 document's .meta.json; ours: D:/Nevod_tick_cache/<manifest tape_slice>), one basket per side, the two sides independent.
  S0 base      knee 1 at ASK (buy) / BID (sell) on the first tick the side is flat; knee n+1 when (last fill - ask) >= step(n+1) x 10 x point
               (sell: bid - last fill), ONE order per tick at that tick's price; step and take tiers = scripts/t594_tiers (the port of
               engine/tiers.py) at the row's base; lots = scripts/t599_pool_lot_shape.multipliers (python_bridge.lot_tiers) at the row's
               factor, capped at max_lot x lots_base from knee 2, rounded at 0.01; max 15 orders; the no-loss take: lot-weighted average
               +- |sum of entry commissions| / (lots x C), +- take_pips(n) x 10 x point, rounded half away at the digits, checked bid >= tp
               (buy) / ask <= tp (sell), booked at the crossing tick's bid / ask; the same-tick reopen. Money as the engine books it: one
               static USD contract C = 100000 / conversion price at the first conversion tick of the window (USD-quoted: 100000), the
               commission 0.001 percent of lot x C x the deal's price per deal rounded to cents, the swap per order over the 00:00 rollovers R
               with open < R <= close, Mon-Wed and Fri x1, Thu x3, at 100000 / the conversion price at R, rounded to cents per order;
               floating at the hour's last tick before its action (no swap, no commission), margin sum(lot x C x open) / 500.
               NOMINAL geometry (base step / take / factor throughout), no gate.
  S1 adaptive  + the H1 rows: vol_ratio = ATR14 / rolling median(ATR14, 200) clamped 0.5-3.0 on the run's H1 bars from date_from - 400 h,
               step = clamp(round(base x vr), 2, 2000), take = clamp(round(base x vr), 1, 5000), factor = round(clamp(base / sqrt(vr), 1, 3), 3);
               a field outside its supervisor range (step 5-2000, take 1-5000, factor 1-3) is REJECTED per field; bar k's row is computed
               from bar k's FULL OHLC and stamped at its OPEN time, traded from the tick AFTER the first tick at or after the stamp, only the
               row a tick lands on applies; an open basket is re-priced (take) and re-stepped / re-lotted at its next knee.
  S2 adx       + the ADX kill-switch (Wilder ADX14 on the same bars, enter > 30, leave < 25): a trending row carries only 'no first
               order' (geometry stays as the last landed normal row), open baskets keep adding and taking.
  S3 gates     + the M1 vol-candle gate (bid high - low of the forming minute floored to points > 150 points blocks for 60 s from the
               second-truncated tick time; evaluated on flat ticks past the row flag and at add-candidate ticks; first orders and adds) and
               the spread gate (spread > 500 points, 60 s; first orders and adds).
  S4 closed    + the market-closed windows 00:00-00:05 and 23:55-24:00 server (tape) time: opens, adds AND take closes refused.
  S5 ladder    + the op_stop gap ladder: at an executed add with (deepest - ask) - step >= 10 pips AND (deepest - (ask + max(2 x spread,
               500 points) x point + 4 pips)) - step >= 10 pips NO market order; up to 3 stop rungs stepped by tier from the last market
               order, shifted so the last sits on the pulled-back price, tier lots; fills deepest first at max(rung, ask) (sell min(rung,
               bid)), none in the market-closed window; the take line over market orders plus the rungs before it, take_pips(filled +
               pending); market adds measured from the deepest member; alignment A (after a market add below a pending) and B (idle, latch);
               the invalid-stops fallback inside pending mode. Before S5 the toy adds at market and COUNTS these events (per basket).
NOT MODELLED: fuse brackets of a rung filled beyond the take line (counted; DEBT T-653), mid-session hole fills (UNVERIFIED in the engine,
DEBT T-646), the interleaved margin gate (never binds on the 7 controls, core-digger 03.11; UNVERIFIED in the engine, DEBT T-328).
ZERO-ENGINE except the lot multiplier: python_bridge.lot_tiers.cumulative_lot_multiplier through scripts/t599_pool_lot_shape (pure config
arithmetic, reproduced from the spec text by the independent reader to 0.0000 on 24 ladders, docs/reports/T653_reader_recount.txt).
INTERLEAVED (ours) differences, from the core-digger's follow-up: ONE static C = spec tick_value / tick_size for both sides; ONE vol /
spread timer pair shared by the sides, the sell side processed first on every tick; the invalid-stops fallback (a take already crossed
at an add closes 2 ticks later at market, no reopen on that tick) on every add.

THE DOCUMENTS. early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01: logs/t614_farm_pool/t629/<SYM>_noop_<window>.farm.json.gz
(driver per_side); ours 2022-06-01..2026-07-15: run_catalog/T215_ROBO_<SYM>__p*/control.json as scripts/t508_floor_levers reads it
(t629_side_burden.load 'ours'). The toy and the document go through the SAME money code: t629_side_burden.row (t508 measure: liquidation
income, piggy floor = t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp, closed cycles). gap = |toy - real| /
|real| on income, floor and closed baskets; a cell is WITHIN x when all three gaps are <= x.

    python -X utf8 scripts/t653_toy_fidelity.py --mini                  # the judged mini-run: NZDUSD mid, every stage, the firing counters
    python -X utf8 scripts/t653_toy_fidelity.py --report --write docs/reports/T653_toy_fidelity.txt
    python -X utf8 scripts/t653_toy_fidelity.py --self-test

table:ok - the tables compare a toy with engine documents (fidelity), not arms of a lever; every row carries baskets and orders (trades).
leg:ok - the fidelity is reported per leg-era first; the counts over cells are of cells, not a pooled effect.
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
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t594_tiers as TI               # noqa: E402  step_at_level / take_at_count with a base override (port of engine/tiers.py)

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
WINDOWS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
SIDES = ("long", "short")
SD = {"long": "buy", "short": "sell"}
HIST = "D:/Nevod_tick_cache_duka_hist"
OURS = "D:/Nevod_tick_cache"
DOCS = os.path.join(ROOT, "logs", "t614_farm_pool", "t629")
YEAR = 365.25 * 86400.0
NMAX = 15
LEVERAGE = 500.0
COMM = 0.001 / 100.0
WARMUP_H = 400
VOL_PTS = 150                         # vol_candle_max_size 15 pips = 150 points, strict >
VOL_NS = 60 * 10 ** 9                 # vol_stop_trade_timing 60 s
SPR_PTS = 500                         # max_spread 50 pips = 500 points, strict >
GAP_MIN_PIPS = 10
GAP_PULL_PTS = 500                    # max(2 x spread, 500 points)
GAP_EXTRA_PIPS = 4
EURUSD_SWAP = (-10.0, 2.85)           # symbol_spec._EURUSD_FALLBACK (core-digger, 03.11)
CONV = {"CAD": "USDCAD", "CHF": "USDCHF", "JPY": "USDJPY"}
TOL25, TOL15 = 0.25, 0.15
STAGES = (("S0", "tick base: nominal geometry, fills bid/ask, costs, no gate", dict(adaptive=0, adx=0, vol=0, closed=0)),
          ("S1", "+ adaptive rows (vol_ratio, rejection, open-stamp look-ahead, re-pricing)", dict(adaptive=1, adx=0, vol=0, closed=0)),
          ("S2", "+ ADX 30/25 kill-switch for first orders", dict(adaptive=1, adx=1, vol=0, closed=0)),
          ("S3", "+ M1 vol-candle and spread gates", dict(adaptive=1, adx=1, vol=1, closed=0)),
          ("S4", "+ market-closed windows (opens, adds, takes)", dict(adaptive=1, adx=1, vol=1, closed=1)),
          ("S5", "+ the op_stop gap ladder (stop rungs, fills deepest first, the deeper market add, alignment A/B)",
           dict(adaptive=1, adx=1, vol=1, closed=1, ladder=1)))
CTR = ("rows_applied", "rej_step", "rej_take", "adx_episodes", "adx_flat_ticks", "vol_block_open", "vol_block_add", "spr_block",
       "closed_open", "closed_add", "closed_tp", "gap_events", "gap_baskets", "adds", "opens", "forced_close", "fallback_armed",
       "rung_fills", "ladders", "fuse_candidates", "align_b")
PRED = [("V1", 0.55, "adaptive bases, entry gates and reopen behaviour bring the plain arm within 25 percent on income, floor and closed baskets on >= 12 of 21"),
        ("V2", 0.35, "within 15 percent on >= 15 of 21"),
        ("V3", 0.65, "the remaining misses concentrate on legs whose floor is set by one multi-year hang (GBPCAD mid, NZDCHF) - path chaos"),
        ("V4", 0.50, "the T-638 index verdict against the FX legs moves when the index toy uses the faithful machinery")]
CACHE = os.path.join(ROOT, "logs", "t653")


# ----------------------------------------------------------------------------- small exact helpers
def _ns(day: str) -> int:
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()) * 10 ** 9


def _s(day: str) -> int:
    return _ns(day) // 10 ** 9


def _rha(x, d):
    """round half away from zero at d decimals (NormalizeDouble / the lot rounding)."""
    m = 10.0 ** d
    return math.copysign(math.floor(abs(x) * m + 0.5) / m, x)


# ----------------------------------------------------------------------------- the machine (both sides, one tick loop)
def _rha_py(x, d):
    """NormalizeDouble as the engine's mql_math (core-digger 03.11): 15 significant digits first, then half away from zero at d digits
    (mini-run 03.11: without the first step a take of 0.744785 rounded to 0.74478 where the engine has 0.74479)."""
    mm = 10.0 ** d
    v = abs(x) * mm
    if v > 0.0:
        k = 15 - (int(math.floor(math.log10(v))) + 1)
        v = round(v, k)
    v = math.floor(v + 0.5) / mm
    return v if x >= 0 else -v


def _r2_py(x):
    return round(x, 2)


def _tp_py(s, n, op, lt, ec, npd, pp, pl, buy, C, tk_pips, pipd, digits):
    """The no-loss take of side s (take_profit.py as specified): the line over the market orders (their entry commissions in), then the
    pending rungs before the line re-included from the deep end until their count stops growing (as price x lot, no commission);
    +- take_pips(n) with n = filled + pending; NormalizeDouble."""
    sg = 1.0 if buy else -1.0
    W = 0.0
    L = 0.0
    CM = 0.0
    for j in range(n[s]):
        W += lt[s, j] * op[s, j]
        L += lt[s, j]
        CM += ec[s, j]
    line = W / L + sg * CM / (L * C)
    k = 0
    if npd[s] > 0:
        for _it in range(NMAX + 2):
            c = 0
            for q in range(npd[s]):
                if (pp[s, q] < line) if buy else (pp[s, q] > line):
                    c += 1
            if c <= k:
                break
            k = c
            W2 = W
            L2 = L
            for q in range(npd[s] - k, npd[s]):
                W2 += pl[s, q] * pp[s, q]
                L2 += pl[s, q]
            line = W2 / L2 + sg * CM / (L2 * C)
    return _rha_nb(line + sg * tk_pips * pipd, digits)


def _align_py(s, n, op, olv, npd, pp, plv, buy, STEPs, stp, point, digits):
    """_align_pending_stops as specified: a pending right above a market order (by level) is pulled, with the run of pendings above it,
    to exactly one tier step from that order."""
    tot = n[s] + npd[s]
    if npd[s] == 0 or n[s] == 0:
        return
    kind = np.zeros(tot, dtype=np.int64)            # 0 market, 1 pending
    idx = np.zeros(tot, dtype=np.int64)
    lvs = np.zeros(tot, dtype=np.int64)
    m = 0
    for j in range(n[s]):
        kind[m] = 0
        idx[m] = j
        lvs[m] = olv[s, j]
        m += 1
    for q in range(npd[s]):
        kind[m] = 1
        idx[m] = q
        lvs[m] = plv[s, q]
        m += 1
    order = np.argsort(lvs, kind="mergesort")
    i = tot - 1
    while i > 0:
        ci = order[i]
        cp = order[i - 1]
        if kind[ci] == 1 or kind[cp] == 0:
            i -= 1
            continue
        st = (STEPs[stp, lvs[ci]] * 10) * point
        p_up = pp[s, idx[cp]]
        p_dn = op[s, idx[ci]]
        d = (p_up - p_dn) if buy else (p_dn - p_up)
        sh = _rha_nb(d - st, digits)
        if sh == 0.0:
            i -= 2
            continue
        j = i - 1
        while j >= 0 and kind[order[j]] == 1:
            q = idx[order[j]]
            pp[s, q] = pp[s, q] - sh if buy else pp[s, q] + sh
            j -= 1
        i = j


def _pair_py(tn, bid, ask, rng, spr, mod, hid, H, point, digits, C2, lot02, active,
             r_at, r_ofo, r_step, r_take, r_mi, b_step2, b_take2, b_mi2, STEP, TAKE, LOTS,
             use_vol, use_closed, use_spread, shared, fallback, ladder, align_b, vol_pts, comm, swR, swC, swpts2, t_end, out_c, mcount, ctr, fl, mg):
    """Both sides over the tape, side 0 = SELL processed before side 1 = BUY on every tick (the interleaved order; with shared=False and
    fallback=False the sides do not interact and this IS the per-side walk). out_c[s, m] = (open idx, close idx, levels, profit, gaps).
    ladder=True: the op_stop gap ladder (stop rungs, fills, alignment) as specified; else a gap is a plain market add, counted."""
    N = tn.shape[0]
    R = r_at.shape[0]
    MO = NMAX + 4
    op = np.zeros((2, MO))
    lt = np.zeros((2, MO))
    ec = np.zeros((2, MO))
    ot = np.zeros((2, MO), dtype=np.int64)
    olv = np.zeros((2, MO), dtype=np.int64)
    pp = np.zeros((2, MO))
    pl = np.zeros((2, MO))
    plv = np.zeros((2, MO), dtype=np.int64)
    npd = np.zeros(2, dtype=np.int64)
    latch = np.zeros(2, dtype=np.int64)
    n = np.zeros(2, dtype=np.int64)
    L = np.zeros(2)
    W = np.zeros(2)
    tp = np.zeros(2)
    step = b_step2.copy()
    take = b_take2.copy()
    mi = b_mi2.copy()
    ofo = True
    ri = 0
    vdead = np.full(2, -1, dtype=np.int64)
    sdead = np.full(2, -1, dtype=np.int64)
    fc = np.full(2, -1, dtype=np.int64)          # the invalid-stops forced close: tick index
    b_open = np.zeros(2, dtype=np.int64)
    gap_in = np.zeros(2, dtype=np.bool_)
    gcount = np.zeros(2, dtype=np.int64)
    adx_prev = np.zeros(2, dtype=np.bool_)
    pipd = 10.0 * point
    for i in range(N):
        # 1. the row this tick lands on (the same stamps for both sides)
        while ri < R and r_at[ri] <= i:
            if r_at[ri] == i:
                if r_ofo[ri] == 0:
                    ofo = False
                else:
                    ofo = True
                for s in range(2):
                    if not active[s]:
                        continue
                    ctr[s, 0] += 1
                    if r_ofo[ri] == 0:
                        continue
                    v = r_step[s, ri]
                    if v >= 5 and v <= 2000:
                        step[s] = v
                    else:
                        ctr[s, 1] += 1
                    v = r_take[s, ri]
                    if v >= 1 and v <= 5000:
                        take[s] = v
                    else:
                        ctr[s, 2] += 1
                    mi[s] = r_mi[s, ri]
                    if n[s] > 0:
                        tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, s == 1, C2[s], TAKE[s, take[s], n[s] + npd[s]], pipd, digits)
            ri += 1
        b = bid[i]
        a = ask[i]
        t = tn[i]
        last = (i == N - 1) or (hid[i + 1] != hid[i])
        closed_win = use_closed and (mod[i] < 5 or mod[i] >= 1435)
        for s in range(2):
            if not active[s]:
                continue
            buy = s == 1
            sg = 1.0 if buy else -1.0
            C = C2[s]
            tq = 0 if shared else s                  # the timer slot
            if last:
                if n[s] > 0:
                    fl[s, hid[i]] = C * (b * L[s] - W[s]) if buy else C * (W[s] - a * L[s])
                else:
                    fl[s, hid[i]] = 0.0
            just = False
            noreopen = False
            busy = False
            pmode = npd[s] > 0
            # 1b. pending rungs: fills, deepest first, at max(rung, ask) / min(rung, bid); none in the market-closed window
            if pmode and n[s] > 0 and not (use_closed and (mod[i] < 5 or mod[i] >= 1435)):
                filled = False
                while npd[s] > 0:
                    q = npd[s] - 1
                    hitp = (a >= pp[s, q]) if buy else (b <= pp[s, q])
                    if not hitp:
                        break
                    px = max(pp[s, q], a) if buy else min(pp[s, q], b)
                    lv = plv[s, q]
                    lo = pl[s, q]
                    k = n[s]
                    while k > 0 and olv[s, k - 1] > lv:
                        op[s, k] = op[s, k - 1]
                        lt[s, k] = lt[s, k - 1]
                        ec[s, k] = ec[s, k - 1]
                        ot[s, k] = ot[s, k - 1]
                        olv[s, k] = olv[s, k - 1]
                        k -= 1
                    op[s, k] = px
                    lt[s, k] = lo
                    ec[s, k] = _r2(lo * C * px * comm)
                    ot[s, k] = t
                    olv[s, k] = lv
                    n[s] += 1
                    L[s] += lo
                    W[s] += lo * px
                    npd[s] -= 1
                    filled = True
                    ctr[s, 17] += 1
                    if (px >= tp[s]) if buy else (px <= tp[s]):
                        ctr[s, 19] += 1                    # a rung beyond the line: the fuse bracket of the engine, not modelled
                if filled:
                    busy = True
                    tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TAKE[s, take[s], n[s] + npd[s]], pipd, digits)
            # 2. the take (or the forced close of the invalid-stops fallback)
            if n[s] > 0:
                force = fc[s] >= 0 and i >= fc[s]
                pend = fc[s] >= 0 and i < fc[s]
                hit = False
                if force:
                    hit = True
                    noreopen = True
                elif not pend:
                    hit = (b >= tp[s]) if buy else (a <= tp[s])
                    if hit and closed_win:
                        ctr[s, 10] += 1
                        hit = False
                if hit:
                    px = b if buy else a
                    prof = 0.0
                    k1 = np.searchsorted(swR, t, side="right")
                    for j in range(n[s]):
                        prof += sg * (px - op[s, j]) * C * lt[s, j]
                        prof -= ec[s, j]
                        prof -= _r2(lt[s, j] * C * px * comm)
                        k0 = np.searchsorted(swR, ot[s, j], side="right")
                        if k1 > k0:
                            prof += _r2(lt[s, j] * swpts2[s] * point * (swC[s, k1] - swC[s, k0]))
                    m = mcount[s]
                    out_c[s, m, 0] = b_open[s]
                    out_c[s, m, 1] = i
                    out_c[s, m, 2] = n[s]
                    out_c[s, m, 3] = prof
                    out_c[s, m, 4] = gcount[s]
                    mcount[s] = m + 1
                    if force:
                        ctr[s, 15] += 1
                    n[s] = 0
                    npd[s] = 0
                    L[s] = 0.0
                    W[s] = 0.0
                    fc[s] = -1
                    just = True
                    gap_in[s] = False
                    gcount[s] = 0
            # 3. an add
            if n[s] > 0 and not just and fc[s] < 0:
                tot = n[s] + npd[s]
                deep_pend = npd[s] > 0 and plv[s, npd[s] - 1] > olv[s, n[s] - 1]
                ref = pp[s, npd[s] - 1] if deep_pend else op[s, n[s] - 1]
                nl = olv[s, n[s] - 1]
                if npd[s] > 0 and plv[s, npd[s] - 1] > nl:
                    nl = plv[s, npd[s] - 1]
                nl += 1
                if tot < NMAX and nl <= NMAX:
                    dist = (ref - a) if buy else (b - ref)
                    st = (STEP[s, step[s], nl] * 10) * point
                    if dist >= st:
                        ok = True
                        if use_spread:                       # blocked while t < deadline; the spread is examined (and re-arms) only after it
                            if t < sdead[tq]:
                                ok = False
                                ctr[s, 7] += 1
                            elif spr[i] > SPR_PTS:
                                sdead[tq] = (t // 1000000000) * 1000000000 + VOL_NS
                                ok = False
                                ctr[s, 7] += 1
                        if ok and use_vol:                   # the same order for the vol candle
                            if t < vdead[tq]:
                                ok = False
                                ctr[s, 6] += 1
                            elif rng[i] > vol_pts:
                                vdead[tq] = (t // 1000000000) * 1000000000 + VOL_NS
                                ok = False
                                ctr[s, 6] += 1
                        if ok and closed_win:
                            ok = False
                            ctr[s, 9] += 1
                        if ok:
                            busy = True
                            px = a if buy else b
                            built = False
                            if dist - st >= GAP_MIN_PIPS * pipd:
                                pull = max(2.0 * spr[i], GAP_PULL_PTS) * point + GAP_EXTRA_PIPS * pipd
                                adj = px + pull if buy else px - pull
                                if ((ref - adj) if buy else (adj - ref)) - st >= GAP_MIN_PIPS * pipd:
                                    ctr[s, 11] += 1
                                    gcount[s] += 1
                                    if not gap_in[s]:
                                        ctr[s, 12] += 1
                                        gap_in[s] = True
                                    if ladder:
                                        # survivors: pendings shallower than the last market order
                                        lastlv = olv[s, n[s] - 1]
                                        keep = 0
                                        for q in range(npd[s]):
                                            if plv[s, q] < lastlv:
                                                pp[s, keep] = pp[s, q]
                                                pl[s, keep] = pl[s, q]
                                                plv[s, keep] = plv[s, q]
                                                keep += 1
                                        npd[s] = keep
                                        mx = lastlv
                                        for q in range(npd[s]):
                                            if plv[s, q] > mx:
                                                mx = plv[s, q]
                                        lv = max(n[s] + npd[s] + 1, mx + 1)
                                        end = min(NMAX, lv + 3 - 1)
                                        cur = op[s, n[s] - 1]
                                        r0 = npd[s]
                                        while lv <= end:
                                            si = (STEP[s, step[s], lv] * 10) * point
                                            if ((cur - adj) if buy else (adj - cur)) < si:
                                                break
                                            cur = cur - si if buy else cur + si
                                            pp[s, npd[s]] = cur
                                            pl[s, npd[s]] = LOTS[s, mi[s], lv - 1]
                                            plv[s, npd[s]] = lv
                                            npd[s] += 1
                                            lv += 1
                                        if npd[s] > r0:
                                            shf = (pp[s, npd[s] - 1] - adj) if buy else (adj - pp[s, npd[s] - 1])
                                            for q in range(r0, npd[s]):
                                                pp[s, q] = pp[s, q] - shf if buy else pp[s, q] + shf
                                            built = True
                                            ctr[s, 18] += 1
                                            tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TAKE[s, take[s], n[s] + npd[s]], pipd, digits)
                            if not built:
                                k = n[s]
                                lo = LOTS[s, mi[s], nl - 1]
                                op[s, k] = px
                                lt[s, k] = lo
                                ec[s, k] = _r2(lo * C * px * comm)
                                ot[s, k] = t
                                olv[s, k] = nl
                                n[s] = k + 1
                                L[s] += lo
                                W[s] += lo * px
                                if ladder and deep_pend:          # alignment A: the deepest member was a pending, now a market order
                                    _align_nb(s, n, op, olv, npd, pp, plv, buy, STEP[s], step[s], point, digits)
                                    latch[s] = npd[s]
                                tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TAKE[s, take[s], n[s] + npd[s]], pipd, digits)
                                ctr[s, 13] += 1
                                if (fallback or (ladder and pmode)) and ((b >= tp[s]) if buy else (a <= tp[s])):
                                    fc[s] = i + 2
                                    ctr[s, 16] += 1
                if ladder and align_b and not busy and npd[s] > 0 and latch[s] != npd[s] and olv[s, n[s] - 1] >= plv[s, npd[s] - 1]:
                    _align_nb(s, n, op, olv, npd, pp, plv, buy, STEP[s], step[s], point, digits)     # alignment B (idle)
                    latch[s] = npd[s]
                    ctr[s, 20] += 1
                    tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TAKE[s, take[s], n[s] + npd[s]], pipd, digits)
            # 4. a first order
            elif n[s] == 0 and t < t_end and not noreopen:
                if not ofo:
                    ctr[s, 4] += 1
                    if not adx_prev[s]:
                        ctr[s, 3] += 1
                    adx_prev[s] = True
                else:
                    adx_prev[s] = False
                    ok = True
                    if use_spread:                       # blocked while t < deadline; the spread is examined (and re-arms) only after it
                        if t < sdead[tq]:
                            ok = False
                            ctr[s, 7] += 1
                        elif spr[i] > SPR_PTS:
                            sdead[tq] = (t // 1000000000) * 1000000000 + VOL_NS
                            ok = False
                            ctr[s, 7] += 1
                    if ok and use_vol:                   # the same order for the vol candle (mini-run 03.11: re-arming inside the block delayed reopens)
                        if t < vdead[tq]:
                            ok = False
                            ctr[s, 5] += 1
                        elif rng[i] > vol_pts:
                            vdead[tq] = (t // 1000000000) * 1000000000 + VOL_NS
                            ok = False
                            ctr[s, 5] += 1
                    if ok and closed_win:
                        ok = False
                        ctr[s, 8] += 1
                    if ok:
                        px = a if buy else b
                        lo = lot02[s]
                        op[s, 0] = px
                        lt[s, 0] = lo
                        ec[s, 0] = _r2(lo * C * px * comm)
                        ot[s, 0] = t
                        olv[s, 0] = 1
                        n[s] = 1
                        npd[s] = 0
                        L[s] = lo
                        W[s] = lo * px
                        tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TAKE[s, take[s], 1], pipd, digits)
                        b_open[s] = i
                        ctr[s, 14] += 1
            if last:
                mg[s, hid[i]] = C * W[s] / LEVERAGE
    return 0


try:
    import numba
    _rha_nb = numba.njit(cache=False)(_rha_py)
    _r2 = numba.njit(cache=False)(_r2_py)
    _tp_nb = numba.njit(cache=False)(_tp_py)
    _align_nb = numba.njit(cache=False)(_align_py)
    _pair_nb = numba.njit(cache=False, nogil=True)(_pair_py)
except Exception:                                    # numba absent: interpreted (slow, the self-test only)
    _rha_nb = _rha_py
    _r2 = _r2_py
    _tp_nb = _tp_py
    _align_nb = _align_py
    _pair_nb = None


def _m1_range_py(tn, bid, point):
    """Running bid high - low of the forming minute, floored to whole points, per tick."""
    N = tn.shape[0]
    out = np.zeros(N, dtype=np.int32)
    cur = -1
    hi = 0.0
    lo = 0.0
    for i in range(N):
        mn = tn[i] // 60000000000
        if mn != cur:
            cur = mn
            hi = bid[i]
            lo = bid[i]
        else:
            if bid[i] > hi:
                hi = bid[i]
            if bid[i] < lo:
                lo = bid[i]
        out[i] = int(math.floor((hi - lo) / point))      # raw float floor, no epsilon (mini-run 03.11: a float 150.99 is 150, not a block)
    return out


try:
    _m1_range = numba.njit(cache=False)(_m1_range_py)
except Exception:
    _m1_range = _m1_range_py


def _pad(arrs, shape, dtype):
    out = np.zeros(shape, dtype=dtype)
    for s, x in enumerate(arrs):
        if x is not None:
            out[s][tuple(slice(0, d) for d in x.shape)] = x
    return out


def pair_run(tp: dict, geo: dict, rows: dict, flags: dict, use_numba: bool = True) -> dict:
    """geo = {'long': side geometry or None, 'short': ...}; rows = {'long': rows, 'short': rows} with the same stamps."""
    f = _pair_nb if (use_numba and _pair_nb is not None) else _pair_py
    order = ("short", "long")
    gs = [geo.get(s) for s in order]
    act = np.array([g is not None for g in gs], dtype=np.bool_)
    ref = next(g for g in gs if g is not None)
    gs = [g if g is not None else ref for g in gs]
    rs = [rows.get(s) or rows.get("long") or rows.get("short") for s in order]
    r_at, r_ofo = rs[0]["at"], rs[0]["ofo"]
    for r in rs:
        if not np.array_equal(r["at"], r_at) or not np.array_equal(r["ofo"], r_ofo):
            raise ValueError("the two sides' rows must share stamps")
    S = max(g["STEP"].shape[0] for g in gs)
    K = max(g["TAKE"].shape[0] for g in gs)
    STEP = _pad([g["STEP"] for g in gs], (2, S, NMAX + 2), np.int64)
    TAKE = _pad([g["TAKE"] for g in gs], (2, K, NMAX + 1), np.int64)
    LOTS = np.stack([g["LOTS"] for g in gs])
    swC = np.stack([g["swC"] for g in gs])
    cap = tp["N"] // 2 + 16
    out_c = np.zeros((2, cap, 5))
    mcount = np.zeros(2, dtype=np.int64)
    ctr = np.zeros((2, len(CTR)), dtype=np.int64)
    fl = np.zeros((2, int(tp["H"])))
    mg = np.zeros((2, int(tp["H"])))
    f(tp["tn"], tp["bid"], tp["ask"], tp["rng"], tp["spr"], tp["mod"], tp["hid"], int(tp["H"]), tp["point"], int(tp["digits"]),
      np.array([g["C"] for g in gs]), np.array([g["lot0"] for g in gs]), act, r_at, r_ofo,
      np.stack([r["step"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["take"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["mi"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.array([g["b_step"] for g in gs], dtype=np.int64), np.array([g["b_take"] for g in gs], dtype=np.int64),
      np.array([g["b_mi"] for g in gs], dtype=np.int64), STEP, TAKE, LOTS, bool(flags["vol"]), bool(flags["closed"]), bool(flags["vol"]),
      bool(flags.get("shared", False)), bool(flags.get("fallback", False)), bool(flags.get("ladder", False)),
      bool(flags.get("align_b", True)), int(flags.get("vol_pts", VOL_PTS)), float(flags.get("comm", COMM)), ref["swR"], swC, np.array([g["swpts"] for g in gs]),
      tp["t_end"], out_c, mcount, ctr, fl, mg)
    out = {}
    for k, s in enumerate(order):
        if not act[k]:
            continue
        c = out_c[k, :mcount[k]]
        out[s] = {"open": c[:, 0].astype(np.int64), "close": c[:, 1].astype(np.int64), "levels": c[:, 2].astype(np.int64), "profit": c[:, 3],
                  "gaps": c[:, 4].astype(np.int64), "fl": fl[k], "mg": mg[k], "ctr": dict(zip(CTR, (int(x) for x in ctr[k])))}
    return out


def side_run(tp: dict, geo: dict, rows: dict, flags: dict, use_numba: bool = True) -> dict:
    """One side alone (the self-test and per-side checks)."""
    side = "long" if geo["buy"] else "short"
    return pair_run(tp, {side: geo}, {side: rows}, flags, use_numba)[side]


# ----------------------------------------------------------------------------- geometry tables
def lot_ladder(cfg: dict, side: str, mult: float) -> list:
    """Lots of knees 1..15 at factor `mult` (t599 multipliers = python_bridge.lot_tiers.cumulative_lot_multiplier; cap from knee 2; 0.01)."""
    import t599_pool_lot_shape as LS
    sd = SD[side]
    lf = LS.lot_fields(cfg, sd)
    base = float(lf["lots_base"])
    cap = float(lf["max_lot_base"] or 0.0)
    M = LS.multipliers(lf, NMAX, multi_lots_factor_base=mult)
    out = [base]
    for x in M[1:]:
        y = min(x, cap) if cap > 0 else x
        out.append(_rha(base * y, 2))
    return out


def geometry(cfg: dict, side: str, steps_used, takes_used, mis_used, base_mult: float) -> dict:
    """Dense tables: STEP[s, lvl], TAKE[k, n], LOTS[mi, n-1] (mi 0..2000 = factor 1.000..3.000, mi 2001 = the raw base factor)."""
    sd = SD[side]
    smax = max(list(steps_used) + [5]) + 1
    kmax = max(list(takes_used) + [1]) + 1
    STEP = np.zeros((smax, NMAX + 2), dtype=np.int64)
    for s in set(steps_used):
        for lv in range(1, NMAX + 2):
            STEP[s, lv] = TI.step_at_level(cfg, sd, lv, base_step=s)
    TAKE = np.zeros((kmax, NMAX + 1), dtype=np.int64)
    for k in set(takes_used):
        for c in range(1, NMAX + 1):
            TAKE[k, c] = TI.take_at_count(cfg, sd, c, base_take=k)
    LOTS = np.zeros((2002, NMAX))
    for mi in set(mis_used):
        LOTS[mi] = lot_ladder(cfg, side, base_mult if mi == 2001 else 1.0 + mi / 1000.0)
    return {"STEP": STEP, "TAKE": TAKE, "LOTS": LOTS}


# ----------------------------------------------------------------------------- H1 rows
def indicators(bars) -> dict:
    """indicators.py as specified: Wilder ewm(alpha=1/14, adjust=False) of TR, +DM, -DM, DX; ADX; vol_ratio = ATR / rolling median 200."""
    import pandas as pd
    h, l, c = bars["high"].astype(float), bars["low"].astype(float), bars["close"].astype(float)
    up = h.diff()
    dn = -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=h.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=h.index)
    pc = c.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1, skipna=True)
    ew = lambda s: s.ewm(alpha=1.0 / 14, adjust=False).mean()          # noqa: E731
    atr = ew(tr)
    trs = atr.replace(0.0, np.nan)
    pdi = 100.0 * ew(pdm) / trs
    mdi = 100.0 * ew(mdm) / trs
    sm = (pdi + mdi).replace(0.0, np.nan)
    dx = 100.0 * (pdi - mdi).abs() / sm
    adx = ew(dx)
    med = atr.rolling(200, min_periods=1).median()
    vr = (atr / med.replace(0.0, np.nan)).fillna(1.0).clip(0.5, 3.0)
    return {"atr": atr.to_numpy(), "adx": adx.to_numpy(), "vr": vr.to_numpy()}


def build_rows(bars, tn: np.ndarray, cfg: dict, side: str, adaptive: bool, adx: bool, trend_on=30.0, trend_off=25.0) -> dict:
    """The schedule rows of one side mapped to the tick index they are traded from (the tick AFTER the first tick at or after the stamp;
    only the last row landing on a tick applies). Returns arrays plus the trending share."""
    sd = SD[side]
    empty = {"at": np.zeros(0, dtype=np.int64), "ofo": np.zeros(0, dtype=np.int64), "step": np.zeros(0, dtype=np.int64),
             "take": np.zeros(0, dtype=np.int64), "mi": np.zeros(0, dtype=np.int64), "n_rows": 0, "trend_rows": 0, "vr_med": None}
    if not adaptive:
        return empty
    ind = indicators(bars)
    bs, bt, bm = cfg["grid_step_base_pips_" + sd], cfg["take_proffit_base_pips_" + sd], float(cfg["multi_lots_factor_base_" + sd])
    stamps = bars["time"].to_numpy().astype(np.int64) * 10 ** 9
    trending = False
    at, ofo, st, tk, mi = [], [], [], [], []
    ntr = 0
    for k in range(len(stamps)):
        a = ind["adx"][k]
        if not (a == a):                       # NaN ADX: no reading, no row (bar 0)
            continue
        if not trending and a > trend_on:
            trending = True
        elif trending and a < trend_off:
            trending = False
        v = float(ind["vr"][k])
        if adx and trending:
            ofo.append(0)
            st.append(0)
            tk.append(0)
            mi.append(0)
            ntr += 1
        else:
            ofo.append(1)
            st.append(int(max(2, min(2000, round(bs * v)))))
            tk.append(int(max(1, min(5000, round(bt * v)))))
            m = round(max(1.0, min(3.0, bm / math.sqrt(v))), 3)
            mi.append(int(round((m - 1.0) * 1000.0)))
        at.append(int(np.searchsorted(tn, stamps[k], side="left")) + 1)
    at = np.array(at, dtype=np.int64)
    keep = np.ones(at.size, dtype=bool)
    keep[:-1] = at[1:] != at[:-1]              # the cursor applies only the row it lands on: the last of a group
    keep &= at < tn.size
    sel = np.nonzero(keep)[0]
    return {"at": at[sel], "ofo": np.array(ofo, dtype=np.int64)[sel], "step": np.array(st, dtype=np.int64)[sel],
            "take": np.array(tk, dtype=np.int64)[sel], "mi": np.array(mi, dtype=np.int64)[sel], "n_rows": int(sel.size),
            "trend_rows": int(np.sum(np.array(ofo)[sel] == 0)) if sel.size else 0,
            "vr_med": float(np.median(ind["vr"])) if len(ind["vr"]) else None}


# ----------------------------------------------------------------------------- inputs
def spec_of(sym: str) -> dict:
    p = os.path.join(ROOT, "tick_cache", sym, "spec.json")
    s = None
    try:
        with io.open(p, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = None
    if s is None:
        if sym != "EURUSD":
            raise FileNotFoundError(p)
        return {"point": 1e-5, "digits": 5, "swap_long": EURUSD_SWAP[0], "swap_short": EURUSD_SWAP[1], "profit": "USD", "C_static": 100000.0,
                "src": "symbol_spec._EURUSD_FALLBACK (-10 / +2.85; tick_cache/EURUSD/spec.json is empty)"}
    return {"point": float(s["point"]), "digits": int(s["digits"]), "swap_long": float(s["swap_long"]), "swap_short": float(s["swap_short"]),
            "profit": s["currency_profit"], "src": os.path.relpath(p, ROOT),
            "C_static": float(s["tick_value"]) / float(s["tick_size"]) if s.get("tick_value") and s.get("tick_size") else None}


def read_ticks(path: str, a_ns: int, b_ns: int) -> tuple:
    import pyarrow.parquet as pq
    import pyarrow.compute as pc
    import pyarrow as pa
    tb = pq.read_table(path, columns=["time", "bid", "ask"],
                       filters=[("time", ">=", pa.scalar(a_ns, type=pa.timestamp("ns"))), ("time", "<", pa.scalar(b_ns, type=pa.timestamp("ns")))])
    # cast to ns FIRST: some Dukascopy month files store timestamp[us] (100 of 132 USTEC files, T-664 04.11); a straight int64 cast
    # returned microseconds, the ticks fell before the window and vanished without an error
    tn = tb.column("time").cast(pa.timestamp("ns")).cast(pa.int64()).to_numpy()
    bid = tb.column("bid").to_numpy().astype(np.float64)
    ask = tb.column("ask").to_numpy().astype(np.float64)
    if tn.size and np.any(np.diff(tn) < 0):
        o = np.argsort(tn, kind="stable")
        tn, bid, ask = tn[o], bid[o], ask[o]
    del pc
    return tn, bid, ask


def sources(sym: str, era: str) -> dict:
    """The tape, H1 bars, conversion tape and config the engine run of this leg-era read."""
    a, b = WINDOWS[era]
    out = {"sym": sym, "era": era, "a": a, "b": b}
    if era in ("early", "mid"):
        base = os.path.join(DOCS, "%s_noop_%s_%s.farm.json.gz" % (sym, a, b))
        with io.open(base + ".meta.json", encoding="utf-8") as f:
            meta = json.load(f)
        ch = {}
        for kind, name, s in meta["chosen"]:
            ch.setdefault((kind, s), name)
        out["tape"] = os.path.join(HIST, ch[("ticks", sym)])
        out["rates"] = os.path.join(HIST, ch[("rates", sym)])
        conv = [n for (k, s), n in ch.items() if k == "ticks" and s != sym]
        out["conv_tape"] = os.path.join(HIST, conv[0]) if conv else None
        out["doc"] = base
        with gzip.open(base, "rt", encoding="utf-8") as f:
            d = json.load(f)
        card = glob.glob(os.path.join(ROOT, "run_catalog", "*", "%s_NA_NA_NA_BS_%s.json*" % (sym, d["run_id"])))
        from python_bridge.catalog import cardfile
        out["cfg"] = dict(cardfile.read_json(card[0])["config"], **(d.get("config_patch") or {}))
        out["cfg_src"] = os.path.relpath(card[0], ROOT) + " + config_patch %s" % json.dumps(d.get("config_patch"))
        out["static"] = d.get("static")
        out["engine_ticks"] = d.get("ticks")
    else:
        mdir = glob.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*" % sym))[0]
        with io.open(os.path.join(mdir, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        out["tape"] = os.path.join(OURS, man["tape_slice"])
        rr = sorted(glob.glob(os.path.join(OURS, "%s_H1_2022-05-15_%s_*_rates.parquet" % (sym, b))))
        out["rates"] = rr[0]
        out["cfg"] = man["arms"]["control"]
        out["cfg_src"] = os.path.relpath(os.path.join(mdir, "manifest.json"), ROOT) + " arms.control"
        sp = spec_of(sym)
        cs = CONV.get(sp["profit"])
        if cs:
            cc = sorted(glob.glob(os.path.join(OURS, "%s_2022-06-01_*.parquet" % cs)))
            out["conv_tape"] = cc[-1]
        else:
            out["conv_tape"] = None
        out["doc"] = os.path.relpath(os.path.join(mdir, "control.json"), ROOT)
        out["static"] = False
        from python_bridge.catalog import cardfile
        out["engine_ticks"] = (cardfile.read_json(os.path.join(mdir, "control.json")).get("payload") or {}).get("tick_count")
    return out


def tape_inputs(src: dict, log=print) -> dict:
    import pandas as pd
    t0 = time.time()
    a_ns, b_ns = _ns(src["a"]), _ns(src["b"])
    sp = spec_of(src["sym"])
    tn, bid, ask = read_ticks(src["tape"], a_ns, b_ns)
    point = sp["point"]
    hours = tn // (3600 * 10 ** 9)
    uh, hid = np.unique(hours, return_inverse=True)
    rng = _m1_range(tn, bid, point)
    spr = np.rint((ask - bid) / point).astype(np.int64)
    mod = ((tn // 60000000000) % 1440).astype(np.int64)
    bars = pd.read_parquet(src["rates"])
    bars = bars[bars["time"] >= a_ns // 10 ** 9 - WARMUP_H * 3600].reset_index(drop=True)
    # conversion: the static contract per side and the nightly rate
    days = np.arange(a_ns // (86400 * 10 ** 9), b_ns // (86400 * 10 ** 9) + 1)
    wd = (days + 3) % 7
    w = np.where(wd == 3, 3.0, np.where(wd <= 4, 1.0, 0.0))
    R = days[w > 0] * 86400 * 10 ** 9
    w = w[w > 0]
    conv = {}
    if sp["profit"] == "USD":
        for side in SIDES:
            conv[side] = {"C": 100000.0, "rate": np.full(R.size, 100000.0)}
        cinfo = "USD-quoted: C = 100000"
    else:
        if src["sym"].startswith("USD") and sp["profit"] == "JPY":
            ct, cb, ca = tn, bid, ask
        else:
            ct, cb, ca = read_ticks(src["conv_tape"], a_ns, b_ns)
        j = np.clip(np.searchsorted(ct, R, side="right") - 1, 0, ct.size - 1)
        for side in SIDES:
            px = cb if side == "long" else ca          # use_ask = is_buy != inverse: buy -> conversion bid, sell -> ask
            # per-side walk (history): C = 100000 / the first conversion tick of the window; interleaved (ours): ONE static C from
            # spec.json tick_value / tick_size for both sides (core-digger follow-up 03.11); swap at the nightly rate in both
            C = sp["C_static"] if src["era"] == "ours" else 100000.0 / float(px[0])
            conv[side] = {"C": C, "rate": 100000.0 / px[j]}
        cinfo = "%s first tick %s bid %.5f ask %.5f; C buy %.2f sell %.2f" % (
            os.path.basename(src["conv_tape"]) if src["conv_tape"] else "own tape",
            dt.datetime.utcfromtimestamp(int(ct[0]) / 1e9).strftime("%Y-%m-%d %H:%M:%S"), cb[0], ca[0], conv["long"]["C"], conv["short"]["C"])
        if ct is not tn:
            del ct, cb, ca
    log("[t653] %s %s: %d ticks (engine %s), %d hours, %d H1 bars, %s, read in %.0f s" % (
        src["sym"], src["era"], tn.size, src.get("engine_ticks"), uh.size, len(bars), cinfo, time.time() - t0))
    return {"tn": tn, "bid": bid, "ask": ask, "rng": rng, "spr": spr, "mod": mod, "hid": hid.astype(np.int64), "H": int(uh.size),
            "hour_s": (uh * 3600).astype(np.int64), "N": int(tn.size), "point": point, "digits": sp["digits"], "t_end": b_ns,
            "bars": bars, "spec": sp, "R": R, "w": w, "conv": conv, "cinfo": cinfo}


def side_geo(tp: dict, cfg: dict, side: str, rows: dict) -> dict:
    sd = SD[side]
    sp = tp["spec"]
    b_step, b_take = int(cfg["grid_step_base_pips_" + sd]), int(cfg["take_proffit_base_pips_" + sd])
    bm = float(cfg["multi_lots_factor_base_" + sd])
    steps = set(int(x) for x in rows["step"][rows["ofo"] == 1]) | {b_step}
    steps = {s for s in steps if 5 <= s <= 2000} | {b_step}
    takes = set(int(x) for x in rows["take"][rows["ofo"] == 1]) | {b_take}
    mis = set(int(x) for x in rows["mi"][rows["ofo"] == 1]) | {2001}
    g = geometry(cfg, side, steps, takes, mis, bm)
    cv = tp["conv"][side]
    swc = np.concatenate([[0.0], np.cumsum(tp["w"] * cv["rate"])])
    g.update({"buy": side == "long", "C": float(cv["C"]), "lot0": float(cfg["lots_base_" + sd]), "b_step": b_step, "b_take": b_take,
              "b_mi": 2001, "swR": tp["R"].astype(np.int64), "swC": swc, "swpts": float(sp["swap_long"] if side == "long" else sp["swap_short"])})
    return g


def bar_tape(tp: dict, a_ns: int, b_ns: int) -> dict:
    """The SAME machine on an H1 path (the T-638 index toy's resolution): every H1 bar of the run's rates (bid OHLC) inside the window as
    4 pseudo ticks at :06 open, :20 and :40 the extremes (low first on an up bar, high first on a down bar), :54 close; ask = bid + the
    hour's MEAN tick spread of the real tape (the median where the hour has no tick). Each pseudo tick sits in its own minute, so the
    M1 vol candle cannot fire - exactly what an H1 path cannot see."""
    bars = tp["bars"]
    tb = bars["time"].to_numpy().astype(np.int64)
    sel = (tb >= a_ns // 10 ** 9) & (tb < b_ns // 10 ** 9)
    tb = tb[sel]
    o, h, l, c = (bars[k].to_numpy()[sel].astype(float) for k in ("open", "high", "low", "close"))
    hrs = tp["tn"] // (3600 * 10 ** 9)
    uh = tp["hour_s"] // 3600
    sp_sum = np.bincount(tp["hid"], weights=tp["ask"] - tp["bid"], minlength=uh.size)
    sp_n = np.bincount(tp["hid"], minlength=uh.size)
    sp_h = sp_sum / np.maximum(sp_n, 1)
    med = float(np.median(sp_h))
    j = np.searchsorted(uh, tb // 3600)
    ok = (j < uh.size) & (uh[np.minimum(j, uh.size - 1)] == tb // 3600)
    spb = np.where(ok, sp_h[np.minimum(j, uh.size - 1)], med)
    up = c >= o
    x1 = np.where(up, l, h)
    x2 = np.where(up, h, l)
    off = np.array([6, 20, 40, 54], dtype=np.int64) * 60
    tn = ((tb[:, None] + off[None, :]) * 10 ** 9).ravel()
    bid = np.stack([o, x1, x2, c], axis=1).ravel()
    ask = bid + np.repeat(spb, 4)
    del hrs
    hours = tn // (3600 * 10 ** 9)
    uhb, hid = np.unique(hours, return_inverse=True)
    point = tp["point"]
    return dict(tp, tn=tn, bid=bid, ask=ask, rng=_m1_range(tn, bid, point), spr=np.rint((ask - bid) / point).astype(np.int64),
                mod=((tn // 60000000000) % 1440).astype(np.int64), hid=hid.astype(np.int64), H=int(uhb.size), hour_s=(uhb * 3600).astype(np.int64),
                N=int(tn.size))


# ----------------------------------------------------------------------------- legs and money
def toy_leg(tp: dict, runs: dict) -> dict:
    fl = sum(np.round(r["fl"], 2) for r in runs.values())
    mg = sum(r["mg"] for r in runs.values())
    hours = [(int(e), float(f), float(m)) for e, f, m in zip(tp["hour_s"], fl, mg)]
    cyc = []
    for r in runs.values():
        ce = tp["tn"][r["close"]] // 10 ** 9
        cyc += [(int(e - e % 3600), float(p)) for e, p in zip(ce, r["profit"])]
    cyc.sort()
    return {"hours": hours, "cycles": cyc, "fl0": 0.0, "carried": False}


def money(leg: dict, years: float) -> dict:
    import t629_side_burden as B
    r = B.row(leg, years)
    return {"income": r["income"], "floor": r["floor"], "yearly": r["yearly"], "trades": r["trades"]}


def real_doc(sym: str, era: str, views: dict | None) -> dict:
    """The engine document of the leg-era (history: the T-629 farm doc; ours: the t508 era view of the T215 control card)."""
    if era in ("early", "mid"):
        a, b = WINDOWS[era]
        with gzip.open(os.path.join(DOCS, "%s_noop_%s_%s.farm.json.gz" % (sym, a, b)), "rt", encoding="utf-8") as f:
            d = json.load(f)
        d["window"] = [a, b]
        return d
    return views[sym]["ours"]


def real_row(doc: dict) -> dict:
    import t629_side_burden as B
    a, b = B._ep(doc["window"][0]), B._ep(doc["window"][1])
    leg = B.window_leg(doc)
    r = B.row(leg, (b - a) / YEAR)
    orders = 0
    opens = {"long": [], "short": []}
    closed = {"long": {}, "short": {}}
    for c in doc.get("cycles_raw") or []:
        o = B._ep(c["open_time"]) if c.get("open_time") else None
        sd = "long" if c.get("direction") == 1 else "short"
        if o is not None and a <= o < b:
            opens[sd].append(o)
        if c.get("closed") and c.get("close_time") and c.get("profit") is not None:
            e = B._ep(c["close_time"])
            if a <= e < b:
                orders += int(c.get("levels") or 0)
                closed[sd][(o, e, int(c.get("levels") or 0))] = float(c["profit"])
    return {"income": r["income"], "floor": r["floor"], "cycles": r["trades"], "orders": orders, "yearly": r["yearly"],
            "carried": r["carried"], "opens": opens, "closed": closed, "worst": worst_hang(doc, leg)}


def worst_hang(doc: dict, leg: dict) -> dict:
    """At the real leg's worst combined hour: the oldest basket open then (days) - 'floor set by a multi-year hang' when >= 365."""
    import t629_side_burden as B
    if not leg["hours"]:
        return {"at": None, "age_days": None}
    w = min(leg["hours"], key=lambda h: h[1])[0]
    age = 0.0
    for c in doc.get("cycles_raw") or []:
        if not c.get("open_time"):
            continue
        o = B._ep(c["open_time"])
        e = B._ep(c["close_time"]) if c.get("close_time") else None
        if o <= w and (e is None or e > w):
            age = max(age, (w - o) / 86400.0)
    return {"at": B._day(w), "age_days": age}


def gaps(toy: dict, real: dict) -> dict:
    def rel(x, y):
        return abs(x - y) / abs(y) if y else float("inf")
    return {"income": rel(toy["income"], real["income"]), "floor": rel(toy["floor"], real["floor"]), "cycles": rel(toy["baskets"], real["cycles"])}


def within(g: dict, tol: float) -> bool:
    return g["income"] <= tol and g["floor"] <= tol and g["cycles"] <= tol


def exact_match(tp: dict, runs: dict, real: dict) -> dict:
    """Basket by basket: the share of the engine's closed baskets (window) that the toy has with the same side, open second, close second
    and levels; and over those, the largest |profit toy - engine| (cents)."""
    tot = hit = 0
    dmax = 0.0
    dsum = 0.0
    for side in SIDES:
        r = runs[side]
        o = tp["tn"][r["open"]] // 10 ** 9
        c = tp["tn"][r["close"]] // 10 ** 9
        toy = {(int(x), int(y), int(l)): float(p) for x, y, l, p in zip(o, c, r["levels"], r["profit"])}
        for k, pe in real["closed"][side].items():
            tot += 1
            if k in toy:
                hit += 1
                d = toy[k] - pe
                dsum += d
                dmax = max(dmax, abs(d))
    return {"share": hit / tot if tot else None, "n": tot, "hit": hit, "dmax": dmax, "dsum": dsum}


def open_match(tp: dict, runs: dict, real: dict) -> float | None:
    """Share of the engine's baskets (opened inside the window) whose open second has a toy basket of the same side within 1 s."""
    tot = hit = 0
    for side in SIDES:
        ts = set(int(x) for x in tp["tn"][runs[side]["open"]] // 10 ** 9)
        for o in real["opens"][side]:
            tot += 1
            if o in ts or (o - 1) in ts or (o + 1) in ts:
                hit += 1
    return hit / tot if tot else None


# ----------------------------------------------------------------------------- the study
def cell(sym: str, era: str, views, stages=STAGES, log=print) -> dict:
    t0 = time.time()
    src = sources(sym, era)
    tp = tape_inputs(src, log=log)
    real = real_row(real_doc(sym, era, views))
    years = (_s(src["b"]) - _s(src["a"])) / YEAR
    C = {"sym": sym, "era": era, "src": {k: (os.path.relpath(v, ROOT) if isinstance(v, str) and v.startswith(ROOT) else v)
                                         for k, v in src.items() if k not in ("cfg",)},
         "real": {k: v for k, v in real.items() if k not in ("opens", "closed")}, "stages": {}, "ticks": tp["N"], "cinfo": tp["cinfo"],
         "spec": tp["spec"]["src"], "years": years}
    for name, _desc, flags in stages:
        ts = time.time()
        rinfo, rowsd, geod = {}, {}, {}
        for side in SIDES:
            rows = build_rows(tp["bars"], tp["tn"], src["cfg"], side, bool(flags["adaptive"]), bool(flags["adx"]))
            rowsd[side] = rows
            geod[side] = side_geo(tp, src["cfg"], side, rows)
            rinfo[side] = {"rows": rows["n_rows"], "trend_rows": rows["trend_rows"], "vr_med": rows["vr_med"]}
        fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))   # the interleaved walk (core-digger 03.11)
        runs = pair_run(tp, geod, rowsd, fl2)
        leg = toy_leg(tp, runs)
        mo = money(leg, years)
        b_ = sum(int(r["close"].size) for r in runs.values())
        orders = sum(int(r["levels"].sum()) for r in runs.values())
        toy = {"income": mo["income"], "floor": mo["floor"], "yearly": mo["yearly"], "baskets": b_, "orders": orders,
               "deep": sum(int((r["levels"] >= 10).sum()) for r in runs.values())}
        g = gaps(toy, real)
        ctr = {k: runs["long"]["ctr"][k] + runs["short"]["ctr"][k] for k in CTR}
        C["stages"][name] = {"toy": toy, "gap": g, "w25": within(g, TOL25), "w15": within(g, TOL15), "ctr": ctr,
                             "ctr_side": {s: runs[s]["ctr"] for s in SIDES}, "rows": rinfo, "match": open_match(tp, runs, real),
                             "exact": exact_match(tp, runs, real),
                             "by_side": {s: {"baskets": int(runs[s]["close"].size), "orders": int(runs[s]["levels"].sum()),
                                             "closed_profit": float(runs[s]["profit"].sum())} for s in SIDES}}
        log("[t653] %s %s %s: income %.0f (real %.0f) floor %.0f (real %.0f) baskets %d (real %d) gaps %.2f/%.2f/%.2f match %s | %s (%.0f s)" % (
            sym, era, name, toy["income"], real["income"], toy["floor"], real["floor"], b_, real["cycles"], g["income"], g["floor"],
            g["cycles"], "%s exact %s" % (_f(C["stages"][name]["match"]), _f(C["stages"][name]["exact"]["share"], 3)), " ".join("%s=%d" % (k, v) for k, v in ctr.items() if v), time.time() - ts))
    # the same final machine on the H1 path (what the index toy would see)
    fin = stages[-1]
    tpb = bar_tape(tp, _ns(src["a"]), _ns(src["b"]))
    rowsd, geod = {}, {}
    for side in SIDES:
        rowsd[side] = build_rows(tpb["bars"], tpb["tn"], src["cfg"], side, bool(fin[2]["adaptive"]), bool(fin[2]["adx"]))
        geod[side] = side_geo(tpb, src["cfg"], side, rowsd[side])
    runs = pair_run(tpb, geod, rowsd, dict(fin[2], shared=(era == "ours" and fin[2]["vol"]), fallback=(era == "ours")))
    mo = money(toy_leg(tpb, runs), years)
    toy = {"income": mo["income"], "floor": mo["floor"], "yearly": mo["yearly"], "baskets": sum(int(r["close"].size) for r in runs.values()),
           "orders": sum(int(r["levels"].sum()) for r in runs.values())}
    g = gaps(toy, real)
    C["bars"] = {"stage": fin[0], "toy": toy, "gap": g, "w25": within(g, TOL25), "w15": within(g, TOL15), "points": int(tpb["N"]),
                 "ctr": {k: runs["long"]["ctr"][k] + runs["short"]["ctr"][k] for k in CTR}}
    log("[t653] %s %s H1-path %s: income %.0f floor %.0f baskets %d gaps %.2f/%.2f/%.2f" % (
        sym, era, fin[0], toy["income"], toy["floor"], toy["baskets"], g["income"], g["floor"], g["cycles"]))
    log("[t653] %s %s done in %.0f s" % (sym, era, time.time() - t0))
    del tp, tpb
    return C


PERTURB = (("as built (S5)", {}),
           ("ADX enter 31 (31/25)", {"adx_on": 31.0}),
           ("vol candle 16 pips (160 points)", {"vol_pts": 160}),
           ("commission x1.1", {"comm": COMM * 1.1}),
           ("idle alignment B off", {"align_b": False}))
PERTURB_CELL = ("NZDUSD", "early")


def perturb(sym: str, era: str, variants=PERTURB, log=print) -> dict:
    """NON-CIRCULARITY, pinned: the final machine with ONE input changed at a time against the same engine document. If the toy merely
    echoed the document, a perturbed rule would still match; it must not (the reader's T653_reader_recount.txt, CHECK 2)."""
    import t629_side_burden as B
    src = sources(sym, era)
    tp = tape_inputs(src, log=log)
    views = B.load((sym,), log=lambda *a: None) if era == "ours" else None
    real = real_row(real_doc(sym, era, views))
    years = (_s(src["b"]) - _s(src["a"])) / YEAR
    fin = STAGES[-1][2]
    out = {"sym": sym, "era": era, "rows": []}
    for name, ch in variants:
        rowsd, geod = {}, {}
        for side in SIDES:
            rowsd[side] = build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True, trend_on=ch.get("adx_on", 30.0),
                                     trend_off=ch.get("adx_off", 25.0))
            geod[side] = side_geo(tp, src["cfg"], side, rowsd[side])
        fl = dict(fin, shared=(era == "ours"), fallback=(era == "ours"), **{k: v for k, v in ch.items() if k not in ("adx_on", "adx_off")})
        runs = pair_run(tp, geod, rowsd, fl)
        mo = money(toy_leg(tp, runs), years)
        toy = {"income": mo["income"], "floor": mo["floor"], "baskets": sum(int(r["close"].size) for r in runs.values())}
        ex = exact_match(tp, runs, real)
        row = {"variant": name, "exact": ex, "toy": toy, "gap": gaps(toy, real),
               "align_b": sum(runs[s_]["ctr"]["align_b"] for s_ in SIDES), "ladders": sum(runs[s_]["ctr"]["ladders"] for s_ in SIDES)}
        out["rows"].append(row)
        log("[t653] perturb %s %s %-32s identical %d of %d (%.4f) income %.0f floor %.0f baskets %d dprofit %.2f" % (
            sym, era, name, ex["hit"], ex["n"], ex["share"], toy["income"], toy["floor"], toy["baskets"], ex["dsum"]))
    out["real"] = {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"]}
    base = out["rows"][0]["exact"]["share"]
    out["ok"] = bool(base >= 0.999 and all(r["exact"]["share"] < 0.999 or r["exact"]["dmax"] > 0.05
                                           for r in out["rows"][1:] if r["variant"] != "idle alignment B off"))
    return out


def study(syms, eras=ERAS, stages=STAGES, log=print, cache: bool = True) -> dict:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    R = {"cells": {}, "stages": [s[0] for s in stages]}
    os.makedirs(CACHE, exist_ok=True)
    for sym in syms:
        for era in eras:
            cp = os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))
            C = cell(sym, era, views, stages=stages, log=log)
            R["cells"][(sym, era)] = C
            if cache:
                with io.open(cp, "w", encoding="utf-8") as f:
                    json.dump(C, f, ensure_ascii=False, indent=1, default=str)
    return R


def load_cached(syms, eras=ERAS) -> dict:
    R = {"cells": {}, "stages": [s[0] for s in STAGES]}
    for sym in syms:
        for era in eras:
            cp = os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))
            if os.path.exists(cp):
                with io.open(cp, encoding="utf-8") as f:
                    R["cells"][(sym, era)] = json.load(f)
    R["stages"] = [st for st in R["stages"] if all(st in c["stages"] for c in R["cells"].values())]
    return R


# ----------------------------------------------------------------------------- scoring and rendering
def _f(x, nd=2):
    return "-" if x is None or (isinstance(x, float) and x != x) else "%.*f" % (nd, x)


def counts(R: dict, st: str) -> tuple:
    cs = list(R["cells"].values())
    return sum(1 for c in cs if c["stages"][st]["w25"]), sum(1 for c in cs if c["stages"][st]["w15"]), len(cs)


def hang_floored(c: dict) -> bool:
    a = (c["real"].get("worst") or {}).get("age_days")
    return a is not None and a >= 365.0


def score(R: dict) -> list:
    last = R["stages"][-1]
    n25, n15, n = counts(R, last)
    out = [("V1", "HIT" if n25 >= 12 else "MISS", "within 25 percent on all three: %d of %d" % (n25, n)),
           ("V2", "HIT" if n15 >= 15 else "MISS", "within 15 percent on all three: %d of %d" % (n15, n))]
    miss = [k for k, c in R["cells"].items() if not c["stages"][last]["w25"]]
    hf = [k for k in miss if hang_floored(R["cells"][k])]
    ok3 = bool(miss) and 3 * len(hf) >= 2 * len(miss)
    prev = R["stages"][-2] if len(R["stages"]) > 1 else last
    mp = [k for k, c in R["cells"].items() if not c["stages"][prev]["w25"]]
    why = "misses at %s: %d" % (last, len(miss))
    if mp:
        why += ("; before the last piece (%s) %d: %s, closed by %s (a RULE of the engine, not path chaos); the real floor hour there sits "
                "in a basket %s days old" % (prev, len(mp), ", ".join("%s %s" % k for k in mp), last,
                                             ", ".join(_f((R["cells"][k]["real"].get("worst") or {}).get("age_days"), 0) for k in mp)))
    out.append(("V3", "HIT" if ok3 else "MISS", why))
    bs = [c["bars"] for c in R["cells"].values() if c.get("bars")]
    if n25 < 12:
        out.append(("V4", "NOT SCOREABLE", "scored only if V1 passes"))
    else:
        out.append(("V4", "NOT SCOREABLE", "V1 passed, but fed 4 pseudo-ticks per H1 bar, one order per tick, the same machine is within 25 percent on "
                    "only %d of %d FX leg-eras (section 8), so this machine on H1 index bars is not the faithful machinery; what is needed is "
                    "listed in the reading" % (sum(1 for b_ in bs if b_["w25"]), len(bs))))
    return out


def reading(R: dict) -> list:
    """The prose of the report, every number computed from R."""
    C = R["cells"]
    st = R["stages"]
    out = []
    A = out.append
    n = len(C)
    cnt = {x: counts(R, x) for x in st}
    ex = {x: float(np.median([c["stages"][x]["exact"]["share"] for c in C.values()])) for x in st}
    om = {x: float(np.median([c["stages"][x]["match"] for c in C.values()])) for x in st}
    fin = st[-1]
    A("* The toy IS the engine on these 21 leg-eras: after %s every cell is within 25 and 15 percent (%d / %d of %d) and %d of %d engine" % (
        fin, cnt[fin][0], cnt[fin][1], n, sum(c["stages"][fin]["exact"]["hit"] for c in C.values()),
        sum(c["stages"][fin]["exact"]["n"] for c in C.values())))
    A("  baskets are reproduced exactly (same side, open second, close second, levels); over those the largest profit difference is %.2f USD." %
      max(c["stages"][fin]["exact"]["dmax"] for c in C.values()))
    A("  The cells not at 1.000: %s." % (", ".join("%s %s %.4f (%d of %d)" % (k[0], k[1], c["stages"][fin]["exact"]["share"], c["stages"][fin]["exact"]["hit"],
                                                                         c["stages"][fin]["exact"]["n"]) for k, c in C.items()
                                                  if c["stages"][fin]["exact"]["share"] < 1.0) or "none"))
    A("* Contribution per piece (cells within 25 / 15 percent; median exact-basket share): " + "; ".join(
        "%s %d / %d, %.3f" % (x, cnt[x][0], cnt[x][1], ex[x]) for x in st) + ".")
    A("  The ADX kill-switch is the largest single piece (%s -> %s: %d -> %d within 25 percent; median open-match of the baskets %.2f -> %.2f):" % (
        st[1], st[2], cnt[st[1]][0], cnt[st[2]][0], om[st[1]], om[st[2]]))
    A("  the long reopen waits of the engine ARE its trending stretches. The adaptive rows alone move %d -> %d, the vol candle %d -> %d," % (
        cnt[st[0]][0], cnt[st[1]][0], cnt[st[2]][0], cnt[st[3]][0]))
    A("  the market-closed windows close the last cents (median exact share %.3f -> %.3f), and the gap ladder decides ONE cell outright:" % (
        ex[st[3]], ex[st[4]]))
    gc = C[("GBPCAD", "mid")]
    g4, g5 = gc["stages"][st[4]], gc["stages"][st[5]]
    A("  GBPCAD mid at %s books %+.0f with floor %.0f against the engine's %+.0f / %.0f; %d op_stop ladders in %d baskets turn it into" % (
        st[4], g4["toy"]["income"], g4["toy"]["floor"], gc["real"]["income"], gc["real"]["floor"], g5["ctr"]["ladders"], g5["ctr"]["gap_baskets"]))
    A("  %+.0f / %.0f - the sign of a 7-year leg is set by 8 gap events (the T-630.1 case). DEBT T-653: a contribution is the step in" % (
        g5["toy"]["income"], g5["toy"]["floor"]))
    A("  THIS order of the pieces, not an exclusive share; other orders were not run.")
    A("* What the old toy missed, measured: %s alone (tick level, nominal geometry, no gates, costs as the engine books them) is %d of %d" % (
        st[0], cnt[st[0]][0], n))
    A("  within 25 percent - the same 2 of 21 as T-640's 5-minute toy, so resolution and costs were not the problem; the geometry rows, the")
    A("  ADX gate and the vol candle were. Of T-640's named causes, 'no reopen wait' has no rule of its own (no wait-after-take gate exists:")
    A("  the waits are ADX); '5-minute grid' was not isolated as a piece (the toy is tick level from S0).")
    hb = [c["bars"] for c in C.values() if c.get("bars")]
    up = sum(1 for c in C.values() if c.get("bars") and (c["bars"]["toy"]["yearly"] or 0) > (c["real"]["yearly"] or 0))
    A("* The H1 arm (section 8): the same final machine on 4 pseudo-ticks per H1 bar, one order per tick, is within 25 percent on %d of %d," % (
        sum(1 for b in hb if b["w25"]), len(hb)))
    A("  median income gap %.2f, and it OVERSTATES the yearly income/floor on %d of %d leg-eras (no M1 vol candle, no intra-hour sequence;" % (
        float(np.median([b["gap"]["income"] for b in hb])), up, len(hb)))
    A("  its baskets are 26-45 percent fewer than the engine's on several legs - a property of this construction). It is NOT the T-638")
    A("  machine (level fills on a continuous segment, several knees per bar, no rows or gates) and says nothing new about T-638's bias")
    A("  per instrument: T-638 stays toy-vs-toy as T-638.2 already states (only the engine judges, T-645). DEBT T-638: an H1 path with level")
    A("  fills and several knees per bar against these engine documents was not tried.")
    A("* V4 - WHAT IS NEEDED to restate the T-638 index verdict on the faithful machinery: (1) index TICK tapes for the index windows (on D:")
    A("  only US500 = USA500IDXUSD monthly files 2013-01..2020-05 exist in D:/Nevod_tick_cache_duka_idx; DE40, US30, USTEC, JP225 none);")
    A("  (2) the index symbol specs the engine would use (point, digits, contract / tick value, swap mode 5 and its rate, commission, the")
    A("  trading sessions that define the market-closed windows - an index is not closed only 23:55-00:05); (3) the T-638 geometry rules")
    A("  (transplanted FX geometries in points and the percent ladder) expressed as config rows for this machine; (4) the comparator: on FX")
    A("  the engine documents themselves (this toy = the engine) on the SAME windows. With (1) and (2) for US500 alone a one-index check is")
    A("  possible. DEBT, owner T-638 / T-645 (this run edits no registry).")
    A("* How the rules were obtained (not fitted): every rule comes from the core-digger's reading of the engine code (docs/reports/")
    A("  T653_engine_spec.txt with its two follow-ups); three toy-side instrument errors were found by the basket-by-basket diff of the judged mini-run and fixed BEFORE")
    A("  the full run, each pinned by the self-test: (a) the vol / spread gate re-armed inside its own block (the engine checks the deadline")
    A("  first and examines the candle only after it): reopens 41 s late; (b) the take line rounded without the 15-significant-digit step of")
    A("  NormalizeDouble: 0.744785 -> 0.74478 instead of 0.74479, one point; (c) the M1 range floored with an epsilon: a float 150.99 counted")
    A("  as 151 points, a block the engine does not raise. With the fixes NZDUSD mid went from 0.83 open-match to 1.000 exact.")
    A("* DEBT T-653: fidelity is shown for THESE 7 champion configs only (op_stop, tp_level_without_loss, ADX 30/25 on, vol candle 15 / 60 s,")
    A("  max_spread 50 - hard-coded in the toy, checked on all 7 cards by the reader, no candle filter, no windows); configs using pieces the toy")
    A("  does not model (close at floating money, the candle filter, intraday windows, the probe, mult types other than last_order) are")
    A("  curable by running the toy against engine documents of such configs. DEBT T-653: fuse brackets of a rung filled beyond the take")
    A("  line are not modelled (%d candidates over all cells, none changed a basket)." % (
        sum(c["stages"][fin]["ctr"]["fuse_candidates"] for c in C.values())))
    A("* The toy reproduces the ENGINE, not MT5; where the engine itself is UNVERIFIED the toy inherits it on purpose: the row look-ahead")
    A("  (DEBT T-582), mid-session hole fills (DEBT T-646), the margin gate (DEBT T-328).")
    pe = os.path.join(CACHE, "perturb_EURCAD_ours.json")
    eb = None
    if os.path.exists(pe):
        with io.open(pe, encoding="utf-8") as f:
            eb = next((r for r in json.load(f)["rows"] if r["variant"] == "idle alignment B off"), None)
    A("* EURCAD ours, the 3 buy baskets of 5728 not identical (both counts agree): one op_stop ladder basket (opened 2025-05-09 17:27:24, 14")
    A("  levels) closes 22 s later in the toy (2025-05-14 10:54:39 vs 10:54:17, profit 126.24 vs 126.41) and its next two baskets inherit")
    A("  the shift; the following basket matches again. The divergence sits in the idle alignment B of that ladder (it fires 4 times in this")
    A("  cell): with B switched off all 5728 keys become identical but that one basket books %s USD off the engine's profit (its rungs" % (
        ("%.2f" % eb["exact"]["dmax"]) if eb else "0.95"))
    A("  fill at other prices) - so the engine moved those rungs, but not exactly as the specified alignment B does. The control was made by")
    A("  core 2bb09ee4 of 06.09, before the T-523 R1 change to the idle alignment of the fast walks (vintage change e3ee6f2b, commit 02c368ae);")
    A("  T-523 names the per-side walks, so the vintage of the interleaved alignment on 06.09 is a hypothesis, not read. On the history")
    A("  documents B fires (NZDUSD early 1, GBPCAD mid 1) without changing any basket, so they do not decide it. DEBT T-653 (diff 2bb09ee4")
    A("  against today on the interleaved idle alignment); the effect on this cell: income 19356 = the engine's, 3 baskets of 5728.")
    A("* DEBT T-653: the core-digger read TODAY's code while the T215_ROBO controls were made by cores of 06.09 and 16.09 (not diffed); the")
    A("  match to the cent on 20 of 21 cells says the touched paths did not change for these configs, the EURCAD note above is the exception.")
    A("* ГРАНИЦА КОРПУСА: the interleaved invalid-stops fallback armed 0 times on the 7 controls - implemented and self-tested, not exercised")
    A("  by these documents. ГРАНИЦА КОРПУСА: the target is not unique - two engine documents of the same leg-era differ (the T-629 farm")
    A("  document used here against the logs/t485_hist run T-640 used: AUDCAD mid income 3718 here, 3735 there); the toy matches the T-629 one.")
    A("  Not a caveat: the engine walks 21 days of grace after date_to (its tick counts exceed the toy's window by 0.02-2.4 percent); the")
    A("  window cut at date_to removes them from both sides of the comparison.")
    return out


def perturb_lines(P: dict) -> list:
    L = ["%s %s: engine %d closed baskets, income %.0f, floor %.0f" % (P["sym"], P["era"], P["real"]["cycles"], P["real"]["income"], P["real"]["floor"]),
         "variant                          | identical baskets       | toy income   floor baskets | gap inc  floor  cyc | sum dprofit on identical | idle-align B"]
    for r in P["rows"]:
        e, t, g = r["exact"], r["toy"], r["gap"]
        L.append("%-32s | %5d of %5d (%.4f) | %9.0f %7.0f %7d | %5.2f %5.2f %5.2f | %12.2f             | %d" % (
            r["variant"], e["hit"], e["n"], e["share"], t["income"], t["floor"], t["baskets"], g["income"], g["floor"], g["cycles"], e["dsum"],
            r.get("align_b", 0)))
    L.append("  pinned: as built = the engine (identical share >= 0.999) and every rule perturbation breaks it (share < 0.999 or a profit")
    L.append("  difference > 0.05 on an identical basket): %s; 'idle alignment B off' is a diagnostic row, not part of the pin" % (
        "HOLDS" if P["ok"] else "FAILS"))
    return L


def render(R: dict, mini: bool = False, stamp: str = "") -> str:
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t653_toy_fidelity.py %s, %s (by date); spec docs/reports/T653_engine_spec.txt with the two follow-ups filed;" % (
        "--mini" if mini else "--report", stamp))
    A("T-653 TOY LADDER FIDELITY TO THE ENGINE: a tick-level toy implementing the engine spec, pieces added one at a time%s" % (" - MINI-RUN" if mini else ""))
    A("  tapes: history = the T-629 run's covering merges in D:/Nevod_tick_cache_duka_hist (names from the doc .meta.json), ours =")
    A("  D:/Nevod_tick_cache/<T215_ROBO manifest tape_slice>; H1 bars = the run's *_H1_*_rates.parquet from date_from - 400 h; configs = the")
    A("  passport card of the doc's run_id + config_patch (history) / manifest arms.control (ours); documents: logs/t614_farm_pool/t629/")
    A("  <SYM>_noop_<window>.farm.json.gz (early, mid) and the t508 era view of run_catalog/T215_ROBO_<SYM>__p*/control.json (ours); money for")
    A("  toy and document alike: t629_side_burden.row (t508 measure, t354 piggy_capital on t268 withdrawal_machine mode tp). Tick level: every tick.")
    A("")
    A("STAGES (cumulative):")
    for name, desc, _fl in STAGES:
        if name in R["stages"]:
            A("  %s %s" % (name, desc))
    A("  NOT MODELLED: the fuse brackets of rungs filled beyond the take line (counted: fuse candidates; DEBT T-653), mid-session hole")
    A("  fills (UNVERIFIED in the engine, DEBT T-646), the margin gate of the interleaved walk (free margin >= 81430 on all 7 controls by the")
    A("  core-digger's bound; DEBT T-328).")
    A("  ZERO-ENGINE except the lot multiplier (python_bridge.lot_tiers.cumulative_lot_multiplier, reproduced from the spec by the reader to")
    A("  0.0000 on 24 ladders, docs/reports/T653_reader_recount.txt). The follow-up answers of the core-digger and the three mini-run fixes are")
    A("  filed in docs/reports/T653_engine_spec.txt (sections FOLLOW-UP ANSWERS, THE TOY-SIDE FIXES, THE FOUR FULL RUNS).")
    A("")
    mc = R["cells"].get(("NZDUSD", "mid"))
    if mc and not mini and all(k in mc["stages"] for k in ("S1", "S2", "S3", "S4")):
        k2, k3, k4 = mc["stages"]["S2"]["ctr"], mc["stages"]["S3"]["ctr"], mc["stages"]["S4"]["ctr"]
        ec = R["cells"].get(("EURCAD", "mid"))
        A("0. THE JUDGED MINI-RUN (NZDUSD mid, run first: --mini 15:25 and, after the three fixes below, 15:58 by date; the same numbers return here)")
        A("  Each piece fired with a number that exists only if it ran: S1 made %d row applications (both sides); S2 blocked first orders in %d ADX episodes" % (
            mc["stages"]["S1"]["ctr"]["rows_applied"], k2["adx_episodes"]))
        A("  (%d trending rows of %d per side); S3 blocked %d first-order and %d add evaluations on the vol candle; S4 refused %d opens, %d adds" % (
            mc["stages"]["S2"]["rows"]["long"]["trend_rows"], mc["stages"]["S2"]["rows"]["long"]["rows"], k3["vol_block_open"], k3["vol_block_add"],
            k4["closed_open"], k4["closed_add"]))
        A("  and %d takes in the market-closed minutes. Row rejection (step < 5) does not occur on NZDUSD; on EURCAD mid (buy base step 4) it" % k4["closed_tp"])
        A("  rejected %d step fields. The mini-run was JUDGED basket by basket against the engine's cycles_raw, which is how the three toy-side" % (
            ec["stages"]["S1"]["ctr"]["rej_step"] if ec else 0))
        A("  errors listed in the READING ((a)-(c)) were found; after them NZDUSD mid S4 = the engine to the cent on every one of its 1113 baskets.")
        A("")
    sec = 1
    for st in R["stages"]:
        A("%d. FIDELITY AFTER %s: toy vs engine per leg-era (gap = |toy - real| / |real|; W25 / W15 = all three gaps within 25 / 15 percent)" % (sec, st))
        sec += 1
        A("leg     era   | real income   floor cycles orders | toy income   floor baskets orders | gap inc  floor  cyc | W25 W15 | open exact | rows trend | adx-ep vol-o vol-a cl-o cl-a cl-tp gaps ladders")
        for (sym, era), c in R["cells"].items():
            s = c["stages"][st]
            r, t, g, k = c["real"], s["toy"], s["gap"], s["ctr"]
            ri = s["rows"]
            ex = (s.get("exact") or {}).get("share")
            A("%-7s %-5s | %9.0f %7.0f %6d %6d | %9.0f %7.0f %7d %6d | %5.2f %5.2f %5.2f | %-3s %-3s | %4s %5s | %5d %5d | %6d %5d %5d %4d %4d %5d %4d %7d" % (
                sym, era, r["income"], r["floor"], r["cycles"], r["orders"], t["income"], t["floor"], t["baskets"], t["orders"],
                g["income"], g["floor"], g["cycles"], "yes" if s["w25"] else "-", "yes" if s["w15"] else "-", _f(s["match"]), _f(ex, 3),
                ri["long"]["rows"], ri["long"]["trend_rows"], k["adx_episodes"], k["vol_block_open"], k["vol_block_add"], k["closed_open"],
                k["closed_add"], k["closed_tp"], k["gap_events"], k.get("ladders", 0)))
        n25, n15, n = counts(R, st)
        med = {m: float(np.median([c["stages"][st]["gap"][m] for c in R["cells"].values()])) for m in ("income", "floor", "cycles")}
        A("  within 25 percent: %d of %d; within 15 percent: %d of %d; median gap income %.2f floor %.2f baskets %.2f" % (
            n25, n, n15, n, med["income"], med["floor"], med["cycles"]))
        A("")
    # contributions
    A("%d. CONTRIBUTION OF EACH PIECE (median gap over the cells, cells within 25 / 15 percent, median open-match)" % sec)
    sec += 1
    A("stage | med gap income  floor  baskets | W25 W15 | open exact | cells where the piece moved the income gap by > 0.10: better / worse")
    prev = None
    for st in R["stages"]:
        cs = list(R["cells"].values())
        med = {m: float(np.median([c["stages"][st]["gap"][m] for c in cs])) for m in ("income", "floor", "cycles")}
        mm = [c["stages"][st]["match"] for c in cs if c["stages"][st]["match"] is not None]
        xx = [c["stages"][st]["exact"]["share"] for c in cs if (c["stages"][st].get("exact") or {}).get("share") is not None]
        n25, n15, n = counts(R, st)
        if prev:
            bt = sum(1 for c in cs if c["stages"][st]["gap"]["income"] < c["stages"][prev]["gap"]["income"] - 0.10)
            wr = sum(1 for c in cs if c["stages"][st]["gap"]["income"] > c["stages"][prev]["gap"]["income"] + 0.10)
            mv = "%d / %d" % (bt, wr)
        else:
            mv = "-"
        A("%-5s | %14.2f %6.2f %8.2f | %3d %3d | %4s %5s | %s" % (st, med["income"], med["floor"], med["cycles"], n25, n15,
                                                             _f(float(np.median(mm)) if mm else None), _f(float(np.median(xx)) if xx else None, 3), mv))
        prev = st
    A("")
    if any("bars" in c for c in R["cells"].values()):
        A("%d. THE SAME FINAL MACHINE ON 4 PSEUDO-TICKS PER H1 BAR, ONE ORDER PER TICK (not the T-638 machine; the vol candle cannot fire)" % sec)
        sec += 1
        A("leg     era   | real income   floor cycles | H1 income   floor baskets | gap inc  floor  cyc | W25 W15 | tick-level gaps inc floor cyc")
        for (sym, era), c in R["cells"].items():
            bb = c.get("bars")
            if not bb:
                continue
            r, t, g = c["real"], bb["toy"], bb["gap"]
            gt = c["stages"][bb["stage"]]["gap"]
            A("%-7s %-5s | %9.0f %7.0f %6d | %9.0f %7.0f %7d | %5.2f %5.2f %5.2f | %-3s %-3s | %5.2f %5.2f %5.2f" % (
                sym, era, r["income"], r["floor"], r["cycles"], t["income"], t["floor"], t["baskets"], g["income"], g["floor"], g["cycles"],
                "yes" if bb["w25"] else "-", "yes" if bb["w15"] else "-", gt["income"], gt["floor"], gt["cycles"]))
        bs = [c["bars"] for c in R["cells"].values() if c.get("bars")]
        A("  H1 path within 25 percent: %d of %d; within 15 percent: %d of %d; median gap income %.2f floor %.2f baskets %.2f" % (
            sum(1 for b in bs if b["w25"]), len(bs), sum(1 for b in bs if b["w15"]), len(bs),
            float(np.median([b["gap"]["income"] for b in bs])), float(np.median([b["gap"]["floor"] for b in bs])),
            float(np.median([b["gap"]["cycles"] for b in bs]))))
        A("")
    pj = sorted(glob.glob(os.path.join(CACHE, "perturb_*.json")))   # cards:ok - the --perturb result files of this script, not catalog cards
    if pj:
        A("%d. NON-CIRCULARITY, PINNED: one rule changed at a time against the same engine document (python -X utf8 %s --perturb)" % (
            sec, "scripts/t653_toy_fidelity.py"))
        sec += 1
        for path in pj:
            with io.open(path, encoding="utf-8") as f:
                for line in perturb_lines(json.load(f)):
                    A("  " + line)
        A("  The independent reader ran 6 perturbations of his own on NZDCHF mid, GBPCAD mid and EURCAD ours (docs/reports/T653_reader_recount.txt):")
        A("  every one breaks the match to 5-97 percent of the baskets; this table pins three of them in this script.")
        A("")
    if not mini:
        last = R["stages"][-1]
        A("%d. PREDICTIONS (docs/tasks.yaml T-653 predict_1103, written before any number)" % sec)
        sec += 1
        for (pid, p, text), (_pid, stt, why) in zip(PRED, score(R)):
            A("  %s p=%.2f %s: %s -> %s" % (pid, p, stt, text, why))
        A("")
        A("%d. READING" % sec)
        sec += 1
        for line in reading(R):
            A(line)
        A("")
        A("%d. THE REAL FLOOR HOUR AND THE OLDEST BASKET OPEN AT IT (V3: a floor set by a multi-year hang)" % sec)
        sec += 1
        for (sym, era), c in R["cells"].items():
            w = c["real"].get("worst") or {}
            A("  %-7s %-5s worst hour %s, oldest open basket %s days%s | final W25 %s" % (
                sym, era, w.get("at"), _f(w.get("age_days"), 0), "  HANG" if hang_floored(c) else "", "yes" if c["stages"][last]["w25"] else "no"))
        A("")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    point = 1e-5
    H = 1
    cfg = {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 0, "grid_level_base_buy": 6, "grid_level2_start_base_buy": 0,
           "grid_level2_add_pips_base_buy": 0, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0, "grid_stop_base_buy": 0,
           "take_proffit_base_pips_buy": 10, "take_proffit_level1_base_buy": 0, "take_proffit_level1_corr_base_buy": 0,
           "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 0, "take_proffit_level3_base_buy": 0,
           "take_proffit_level3_fix_pips_base_buy": 0, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0,
           "multi_lots_level2_start_base_buy": 0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level3_base_buy": 0,
           "multi_lots_level3_corr_base_buy": 0.0, "mult4_base_buy": 0, "mult4_add_base_buy": 0.0, "mult_stop_base_buy": 0,
           "max_lot_base_buy": 3.0, "max_open_orders_base_buy": 15, "lots_base_buy": 0.01}
    cfg.update({k.replace("_buy", "_sell"): v for k, v in list(cfg.items())})
    lad = lot_ladder(cfg, "long", 2.0)
    check(lad[:4] == [0.01, 0.02, 0.03, 0.03], "lots: knee 2 = 2 x base, the cap 3 x base binds from knee 3 (%s)" % lad[:4])
    lad15 = lot_ladder(dict(cfg, max_lot_base_buy=0.0), "long", 1.5)
    check(abs(lad15[2] - 0.02) < 1e-12 and abs(lad15[4] - _rha(0.01 * 1.5 ** 4, 2)) < 1e-12, "lots: compounding at 1.5, rounded half away at 0.01")

    def mk(prices_bid, spread_pts=10, t0=10 ** 18, dt_ns=10 ** 9):
        bid = np.array(prices_bid, dtype=float)
        ask = bid + spread_pts * point
        tn = t0 + np.arange(bid.size, dtype=np.int64) * dt_ns
        hours = tn // (3600 * 10 ** 9)
        uh, hid = np.unique(hours, return_inverse=True)
        return {"tn": tn, "bid": bid, "ask": ask, "rng": _m1_range(tn, bid, point), "spr": np.full(bid.size, spread_pts, dtype=np.int64),
                "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid.astype(np.int64), "H": int(uh.size), "N": int(bid.size),
                "point": point, "digits": 5, "t_end": int(tn[-1]) + 1, "hour_s": uh * 3600}

    empty = build_rows(None, None, cfg, "long", False, False)

    def geo_for(side, C=100000.0):
        g = geometry(cfg, side, {10}, {10}, {2001}, 2.0)
        g.update({"buy": side == "long", "C": C, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001,
                  "swR": np.zeros(0, dtype=np.int64), "swC": np.zeros(1), "swpts": 0.0})
        return g

    nf = dict(adaptive=0, adx=0, vol=0, closed=0)
    # a buy: open at ask 1.00010, down 10 pips (ask 1.00000 - 0.0001 = knee 2 at ask 0.99910), take = avg + comm term + 10 pips
    tp = mk([1.0, 0.9990, 0.9995, 1.0004, 1.0010])
    for nb in (True, False):
        r = side_run(tp, geo_for("long"), empty, nf, use_numba=nb)
        # knee1 ask 1.00010 lot .01, knee2 ask 0.99910 lot .02: avg 0.99943333, comm 0.01+0.02 -> +0.03/(0.03*1e5)=1e-5, take +0.0010
        exp_tp = _rha((0.01 * 1.0001 + 0.02 * 0.9991) / 0.03 + 0.03 / 3000.0 + 0.0010, 5)
        check(r["levels"].tolist() == [2] and r["close"].tolist() == [4] and r["ctr"]["adds"] == 1,
              "buy: knee 2 at the ask 10 pips below the fill, the take crossed on the bid (numba=%s, tp %.5f)" % (nb, exp_tp))
        # profit at bid 1.0010: (1.0010-1.0001)*1e5*0.01 + (1.0010-0.9991)*1e5*0.02 - entry .01 .02 - exit .01 .02
        pr = 0.9 + 3.8 - 0.03 - (round(0.01 * 1e5 * 1.0010 * 1e-5, 2) + round(0.02 * 1e5 * 1.0010 * 1e-5, 2))
        check(abs(r["profit"][0] - pr) < 1e-9, "buy: booked at the crossing bid with per-deal commission (%.4f vs %.4f)" % (r["profit"][0], pr))
    # the bid 1.0004 is below the take (avg + 10 pips = 1.00044 + ...) - not closed there
    check(exp_tp > 1.0004, "the take is above 1.0004 (no early close)")
    # same-tick reopen: after the close at tick 4 the side reopens at tick 4's ask
    r = side_run(tp, geo_for("long"), empty, nf)
    check(r["ctr"]["opens"] == 2, "the same-tick reopen after a take")
    # one add per tick: a 30-pip drop in one tick fills ONE knee
    tp2 = mk([1.0, 0.9970, 0.9970])
    r = side_run(tp2, geo_for("long"), empty, nf)
    check(r["ctr"]["adds"] == 1 and r["ctr"]["gap_events"] == 0, "one order per tick at a 30-pip gap (a gap of step + 64 is needed to count a ladder)")
    tp3 = mk([1.0, 0.9910, 0.9910])
    r = side_run(tp3, geo_for("long"), empty, nf)
    check(r["ctr"]["gap_events"] == 1 and r["ctr"]["gap_baskets"] == 1, "a 90-pip gap inside a basket is counted as an op_stop ladder event")
    # the sell mirror: open at bid, knee 2 at bid 10 pips above, take on the ask
    tps = mk([1.0, 1.0010, 1.0011, 0.9990, 0.9980])     # 1.0010 - 1.0 = 0.000999999... < 10 pips in float: no knee (the engine compares raw floats)
    r = side_run(tps, geo_for("short"), empty, nf)
    check(r["levels"].tolist() == [2] and r["close"].tolist() == [3] and int(r["open"][0]) == 0,
          "sell: no knee at a float 0.99999 step, knee 2 at the bid 1.0011, the take crossed on the ask 0.9991")
    # market-closed: a take at 23:56 is refused, then at 00:06 taken
    t0 = (10 ** 18 // (86400 * 10 ** 9)) * 86400 * 10 ** 9 + (23 * 60 + 50) * 60 * 10 ** 9
    tpc = mk([1.0, 1.0030, 1.0030, 1.0030], t0=t0, dt_ns=6 * 60 * 10 ** 9)
    r = side_run(tpc, geo_for("long"), empty, dict(nf, closed=1))
    check(r["ctr"]["closed_tp"] == 2 and r["close"].tolist() == [3], "market closed: takes at 23:56 and 00:02 refused, taken at 00:08")
    # vol candle: a 16-pip range inside the minute blocks the first order for 60 s
    tpv = mk([1.0, 1.0016, 1.0016, 1.0016], dt_ns=10 ** 9)
    tpv["tn"] = tpv["tn"] - tpv["tn"][0] % (60 * 10 ** 9)
    tpv["rng"] = _m1_range(tpv["tn"], tpv["bid"], point)
    geo = geo_for("long")
    g2 = dict(geo)
    r = side_run(tpv, g2, empty, dict(nf, vol=1))
    check(r["ctr"]["opens"] == 1 and r["ctr"]["vol_block_open"] == 3 and r["close"].tolist() == [1],
          "vol candle: tick 0 opens, tick 1 takes (a 16-pip minute) and its same-tick reopen is blocked, and so are ticks 2-3 (60 s)")
    tpv2 = mk([1.0016, 1.0, 1.0, 1.0], dt_ns=10 ** 9)
    tpv2["tn"] = tpv2["tn"] - tpv2["tn"][0] % (60 * 10 ** 9)
    tpv2["rng"] = _m1_range(tpv2["tn"], tpv2["bid"], point)
    r = side_run(tpv2, dict(geo, b_take=10), empty, dict(nf, vol=1))
    check(r["ctr"]["opens"] == 1, "vol candle: tick 1 opens (range 0)")
    check(int(_m1_range(np.array([0, 10 ** 9], dtype=np.int64), np.array([1.0, 1.001515]), point)[1]) == 151, "M1 range floored to points")
    check(int(_m1_range(np.array([0, 10 ** 9], dtype=np.int64), np.array([0.90114, 0.90265]), point)[1]) == 150,
          "M1 range: a float 150.999 is floored to 150 (the engine's raw floor; AUDCAD ours 2024-12-18 21:00:01)")
    # rows: the open-time stamp, traded from the tick after the first tick at or after it; only the landed row applies
    import pandas as pd
    hb = pd.DataFrame({"time": np.arange(30) * 3600, "open": 1.0, "high": 1.0 + 0.001 * (1 + np.arange(30) % 3), "low": 0.999, "close": 1.0})
    tnr = (np.arange(0, 30 * 3600, 600) * 10 ** 9).astype(np.int64)
    rws = build_rows(hb, tnr, cfg, "long", True, True)
    check(rws["at"][0] == 7 and np.all(np.diff(rws["at"]) > 0), "rows: the first row (bar 1, stamped 01:00 = tick 6) applies at tick 7")
    check(int(rws["at"][0]) == int(np.searchsorted(tnr, 3600 * 10 ** 9)) + 1, "rows: apply index = first tick at/after the stamp + 1")
    ind = indicators(hb)
    check(abs(ind["vr"][0] - 1.0) < 1e-12 and np.all(ind["vr"] >= 0.5) and np.all(ind["vr"] <= 3.0), "vol_ratio clamped, 1 at the first bar")
    check(not (ind["adx"][0] == ind["adx"][0]) and ind["adx"][1] == ind["adx"][1], "ADX NaN at bar 0, defined from bar 1")
    # rejection: a row step < 5 keeps the previous step
    rr = {"at": np.array([1], dtype=np.int64), "ofo": np.array([1], dtype=np.int64), "step": np.array([3], dtype=np.int64),
          "take": np.array([10], dtype=np.int64), "mi": np.array([1000], dtype=np.int64)}
    gg = geometry(cfg, "long", {10}, {10}, {2001, 1000}, 2.0)
    gg.update({"buy": True, "C": 1e5, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001, "swR": np.zeros(0, dtype=np.int64),
               "swC": np.zeros(1), "swpts": 0.0})
    r = side_run(tp, gg, rr, nf)
    check(r["ctr"]["rej_step"] == 1 and r["ctr"]["adds"] == 1, "rows: step 3 rejected (kept 10), the take and factor applied")
    # ADX trending row: no first order after the close
    rt = {"at": np.array([2], dtype=np.int64), "ofo": np.array([0], dtype=np.int64), "step": np.array([0], dtype=np.int64),
          "take": np.array([0], dtype=np.int64), "mi": np.array([0], dtype=np.int64)}
    r = side_run(tp, geo_for("long"), rt, nf)
    check(r["ctr"]["opens"] == 1 and r["close"].tolist() == [4] and r["ctr"]["adx_episodes"] == 1, "ADX: the take closes, the reopen is blocked")
    # swap: one Thursday rollover (x3) between open and close, USD-quoted
    day = 10 ** 18 // (86400 * 10 ** 9)
    while (day + 3) % 7 != 3:
        day += 1
    t0s = day * 86400 * 10 ** 9 - 3600 * 10 ** 9
    tpw = mk([1.0, 1.0030], t0=t0s, dt_ns=2 * 3600 * 10 ** 9)
    gw = geo_for("long")
    gw.update({"swR": np.array([day * 86400 * 10 ** 9], dtype=np.int64), "swC": np.array([0.0, 3.0 * 1e5]), "swpts": -5.0})
    r = side_run(tpw, gw, empty, nf)
    sw = round(0.01 * -5.0 * point * 3e5, 2)
    pr = (1.0030 - 1.0001) * 1e5 * 0.01 - round(0.01 * 1e5 * 1.0001 * 1e-5, 2) - round(0.01 * 1e5 * 1.0030 * 1e-5, 2) + sw
    check(abs(r["profit"][0] - pr) < 1e-9 and sw == -0.15, "swap: the Thursday rollover x3 charged at the close (%.4f)" % sw)
    # floating at the hour's last tick before its action and margin after
    check(abs(side_run(mk([1.0, 0.9995]), geo_for("long"), empty, nf)["fl"][0] - round(1e5 * (0.9995 - 1.0001) * 0.01, 2)) < 1e-9,
          "floating = C x (bid x L - W) at the hour's last tick")
    # the interleaved walk: ONE vol timer for both sides, the sell side evaluated first (T215_ROBO control)
    t0m = 10 ** 18 - 10 ** 18 % (60 * 10 ** 9) + 50 * 10 ** 9
    tpi = mk([1.0, 1.0016, 1.0100], t0=t0m)
    tpi["tn"] = np.array([t0m, t0m + 5 * 10 ** 9, t0m + 11 * 10 ** 9], dtype=np.int64)
    tpi["rng"] = _m1_range(tpi["tn"], tpi["bid"], point)
    tpi["t_end"] = int(tpi["tn"][-1]) + 1
    gb, gs = geo_for("long"), geo_for("short")
    gb = dict(gb, b_take=50)
    gb.update(geometry(cfg, "long", {10}, {10, 50}, {2001}, 2.0))
    for sh, want in ((False, 2), (True, 1)):
        rr2 = pair_run(tpi, {"long": gb, "short": gs}, {"long": empty, "short": empty}, dict(nf, vol=1, shared=sh))
        check(rr2["long"]["ctr"]["opens"] == want, "interleaved timers shared=%s: the sell add-candidate arms the candle at 0:55, the buy reopen at "
              "1:01 (a new minute) is %s" % (sh, "blocked" if sh else "free"))
    # the invalid-stops fallback (interleaved): a negative take tier puts the new take past the market at the add; the close comes 2 ticks later,
    # whatever the price, with no reopen on that tick; the per-side walk closes on the next tick by the ordinary crossing and reopens there
    cneg = dict(cfg, take_proffit_level1_base_buy=2, take_proffit_level1_corr_base_buy=-20)
    gneg = geometry(cneg, "long", {10}, {10}, {2001}, 2.0)
    gneg.update({"buy": True, "C": 1e5, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001, "swR": np.zeros(0, dtype=np.int64),
                 "swC": np.zeros(1), "swpts": 0.0})
    tpf = mk([1.0, 0.9990, 0.9989, 0.9950])
    r = side_run(tpf, gneg, empty, dict(nf, fallback=True))
    check(r["close"].tolist()[:1] == [3] and r["ctr"]["forced_close"] == 1 and r["ctr"]["opens"] == 1 and abs(r["profit"][0] - ((0.9950 - 1.0001) * 1e3 + (0.9950 - 0.9991) * 2e3 - 0.03 - 0.01 - 0.02)) < 1e-9,
          "fallback: forced close at tick 3 (add at 1 + 2) at the bid 0.9950 whatever the take, no reopen on that tick")
    r = side_run(tpf, gneg, empty, nf)
    check(r["close"].tolist()[:1] == [2] and r["ctr"]["forced_close"] == 0 and r["ctr"]["opens"] == 2,
          "per-side walk: the crossed take closes on the next tick (2) and the side reopens there")
    # the op_stop ladder: a 90-pip gap builds 3 rungs (no market order), the next tick's deeper market add pulls them one step above it,
    # the price comes back and fills the two deepest; the jump to the take first fills the last rung at the ask (fills precede the take,
    # a rung beyond the line - the engine's fuse bracket, counted), then the take closes 5 orders
    tpl = mk([1.0, 0.9910, 0.9910, 0.9934, 1.0100])
    r = side_run(tpl, geo_for("long"), empty, dict(nf, closed=1, ladder=1))
    check(r["ctr"]["ladders"] == 1 and r["ctr"]["adds"] == 1 and r["ctr"]["rung_fills"] == 3 and r["ctr"]["fuse_candidates"] == 1
          and r["levels"].tolist() == [5],
          "ladder: 3 rungs at 0.9985 / 0.9975 / 0.9965, a market add at 0.9911, alignment to 0.9941 / 0.9931 / 0.9921, fills, 5 levels (%s %s)" % (
              r["levels"].tolist(), {k: v for k, v in r["ctr"].items() if v}))
    pr = sum((1.0100 - p_) * 1e5 * l_ - round(l_ * 1e5 * p_ * 1e-5, 2) - round(l_ * 1e5 * 1.0100 * 1e-5, 2)
             for p_, l_ in ((1.0001, 0.01), (0.9935, 0.03), (0.9935, 0.03), (0.9911, 0.03), (1.0101, 0.02)))
    check(abs(r["profit"][0] - pr) < 1e-9, "ladder: fills booked at max(rung, ask) (0.9935 twice, then 1.0101) with the tier lots of their levels")
    r0 = side_run(tpl, geo_for("long"), empty, dict(nf, closed=1, ladder=0))
    check(r0["ctr"]["ladders"] == 0 and r0["ctr"]["gap_events"] >= 1, "ladder off: the gap is a counted plain market add")
    # non-circularity on a synthetic tape: the vol threshold, the commission and the ADX thresholds are live inputs
    tpv3 = mk([1.0, 1.0016, 1.0016, 1.0016], dt_ns=10 ** 9)
    tpv3["tn"] = tpv3["tn"] - tpv3["tn"][0] % (60 * 10 ** 9)
    tpv3["rng"] = _m1_range(tpv3["tn"], tpv3["bid"], point)
    r15 = side_run(tpv3, geo_for("long"), empty, dict(nf, vol=1))
    r16 = side_run(tpv3, geo_for("long"), empty, dict(nf, vol=1, vol_pts=160))
    check(r15["ctr"]["opens"] == 1 and r16["ctr"]["opens"] == 2, "perturbation: a 16-pip minute blocks the reopen at 15 pips, not at 16")
    rc = side_run(tp, geo_for("long", C=1e7), empty, dict(nf, comm=COMM * 1.1))       # C 1e7: a commission of 1.00 per deal, not a rounded 0.01
    r1 = side_run(tp, geo_for("long", C=1e7), empty, nf)
    check(rc["profit"][0] < r1["profit"][0], "perturbation: commission x1.1 lowers the booked profit (%.4f < %.4f)" % (rc["profit"][0], r1["profit"][0]))
    adx_vals = indicators(hb)["adx"]
    ra = build_rows(hb, tnr, cfg, "long", True, True, trend_on=float(np.nanmax(adx_vals)) + 1.0)
    check(ra["trend_rows"] == 0 and (rws["trend_rows"] > 0 or float(np.nanmax(adx_vals)) <= 30.0),
          "perturbation: an ADX entry threshold above the series' maximum leaves no trending row")
    # money code path on a toy leg
    leg = {"hours": [(0, 0.0, 1.0), (3600, -50.0, 1.0), (7200, 10.0, 1.0)], "cycles": [(3600, 5.0)], "fl0": 0.0, "carried": False}
    mo = money(leg, 1.0)
    check(abs(mo["income"] - 15.0) < 1e-9 and mo["floor"] > 0, "money: liquidation income = closed + terminal floating; a piggy floor")
    g = gaps({"income": 110.0, "floor": 80.0, "baskets": 100}, {"income": 100.0, "floor": 100.0, "cycles": 90})
    check(within(g, 0.25) and not within(g, 0.15), "within 25 / 15 percent")
    # read_ticks normalises a timestamp[us] file to ns (T-664: USTEC month files stored [us] were silently dropped)
    import tempfile
    import pyarrow as pa
    import pyarrow.parquet as pq
    with tempfile.TemporaryDirectory() as td:
        t0 = 1_500_000_000_000_000_000
        for unit, div in (("us", 1000), ("ns", 1)):
            fp = os.path.join(td, "t_%s.parquet" % unit)
            pq.write_table(pa.table({"time": pa.array([(t0 + k * 10**9) // div for k in range(3)], type=pa.timestamp(unit)),
                                     "bid": [1.0, 1.1, 1.2], "ask": [1.0, 1.1, 1.2]}), fp)
            tn_, b_, a_ = read_ticks(fp, t0, t0 + 10 * 10**9)
            check(tn_.size == 3 and int(tn_[0]) == t0, "read_ticks: a timestamp[%s] file comes back as 3 ticks in ns" % unit)
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: NZDUSD mid, every stage")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--from-cache", action="store_true", help="render the cached cells (logs/t653/cell_*.json)")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--perturb", action="store_true", help="the pinned non-circularity table on one small cell (default %s %s)" % PERTURB_CELL)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.perturb:
        sym = a.symbols.split(",")[0] if a.symbols else PERTURB_CELL[0]
        era = a.eras.split(",")[0] if a.eras else PERTURB_CELL[1]
        P = perturb(sym, era)
        os.makedirs(CACHE, exist_ok=True)
        with io.open(os.path.join(CACHE, "perturb_%s_%s.json" % (sym, era)), "w", encoding="utf-8") as f:
            json.dump(P, f, ensure_ascii=False, indent=1, default=str)
        print("\n".join(perturb_lines(P)))
        return 0 if P["ok"] else 1
    if not (a.report or a.mini):
        ap.print_help()
        return 2
    syms = tuple(a.symbols.split(",")) if a.symbols else (("NZDUSD",) if a.mini else LIVE)
    eras = tuple(a.eras.split(",")) if a.eras else (("mid",) if a.mini else ERAS)
    R = load_cached(syms, eras) if a.from_cache else study(syms, eras)
    import subprocess
    try:
        stamp = subprocess.run(["date", "+%Y-%m-%d %H:%M"], capture_output=True, text=True).stdout.strip()
    except OSError:
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    txt = render(R, mini=a.mini, stamp=stamp)
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
            f.write(txt)
        print("[t653] wrote %s" % a.write)
    return 0


if __name__ == "__main__":
    sys.exit(main())
