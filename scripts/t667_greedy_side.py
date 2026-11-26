# -*- coding: utf-8 -*-
"""T-667: GREEDY HEALTHY SIDE - the trend premise behind a deep basket, measured; then the healthy side with the ADX gate bypassed.

WHY (docs/tasks.yaml T-667, the operator's word 05.11.2026 about 11:05). T-660 judged the arms by income/floor; the premise itself - that a
deep basket announces a price which keeps going, and that the healthy side then trades that stretch - was never measured, and the champions'
own ADX kill-switch stops the healthy side at the floor hour on 16 of 21 cells (T-660 reading B). A lab question; nothing goes live.

STEP 1 (the direct measure, on the control cells, K = 8 and 12; 7 legs x 3 eras, lead with early and mid, ours is in-sample).
  a) every time the sick side's live basket FIRST holds K filled knees: the mid-price move over 1 / 5 / 20 days in the sick side's ADVERSE
     direction (sell side sick = price up), in units of the leg's own daily ATR(14 trading days, the days before the moment). Independent
     observation = a cluster: episodes of one side whose reach moments lie within 20 days of the cluster's first one are one cluster (the
     LEADER is measured; distinct baskets are counted beside). Placebo = 20 seeded draws per leader of a tape hour with the same hour of
     the week (unix hour mod 168) at which NEITHER side holds K+ knees, same direction, same measure. Per leg-era: mean, median, share of
     leaders whose move continued (> 0), placebo beside; excess = mean - placebo mean; scripts/leg_or_law.py word per K and horizon (effect =
     excess in ATR per leg, material 0.10 ATR).
  b) the healthy side's baskets opened while triggered (the opposite side holds K+ knees; in the control these are the opens the ADX gate
     did not stop) against the rest: count, profit per basket, profit per day held, mean knees, share reaching 8+ (the rest contains the sick
     baskets themselves, so its 8+ share is the base rate).
  c) the share of triggered time during which the landed H1 row is trending (ADX 30/25: no first order on either side), and of it the
     time the healthy side is flat (the gate is binding).
STEP 2 (6 FIXED arms, no search): G0 = while the opposite side holds K+ filled knees the healthy side's NEW baskets ignore the ADX gate
  (the gate decision only: adaptive rows, vol-candle and spread gates, market-closed windows unchanged); GT = G0 + take x2; GL = G0 +
  lot x2 (T-660's tables, applied to every basket opened while triggered). K in (8, 12). Kernel = t660's carried again (t653 imported,
  not edited); mode 0 is the replica and is PINNED on every cell exactly as in T-660 (bit for bit against t653, engine document within 0.1
  percent); money = piggy rule only (t640_replica.money_of -> t508 measure -> t354 piggy_capital on t268 withdrawal_machine mode tp).
STEP 3 (the catastrophe ledger): per arm the extra income against the control split by how the sick basket that was live at the healthy
  basket's open ended - recovered shallow (closed with fewer than K+4 knees), deeper (closed after holding K+4 or more), open at the window
  end - and the worst floating hour of the healthy side's triggered baskets named by date, with the floor delta beside it.

    python -X utf8 scripts/t667_greedy_side.py --mini                          # judged mini-run: NZDCHF early, G0 and GT at K=8
    python -X utf8 scripts/t667_greedy_side.py --run [--symbols A,B --eras early,mid --skip-done]   # cells into logs/t667/
    python -X utf8 scripts/t667_greedy_side.py --report --write docs/reports/T667_greedy_side.txt
    python -X utf8 scripts/t667_greedy_side.py --self-test

leg:ok - every lever verdict here is per leg-era first and the per-leg word comes from scripts/leg_or_law.py; the portfolio is reference.
"""
from __future__ import annotations

import argparse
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

import t653_toy_fidelity as T        # noqa: E402  the replica: imported, not edited
import t640_replica as R             # noqa: E402  control check, money and verdict code
import t660_healthy_side as H        # noqa: E402  tables (side_geo_x), inputs; its kernel is NOT used (carried below)

LIVE = T.LIVE
ERAS = T.ERAS
ORDER = ("short", "long")             # kernel side index 0 = SELL, 1 = BUY
TIE = R.TIE
MATERIAL = R.MATERIAL
MAT_ATR = 0.10
KA, KB = 8, 12
KS = (8, 12)
HOR = (1, 5, 20)
DAY = 86400 * 10 ** 9
NPLAC = 20
SEED = 667
MODE = {"control": 0, "G0": 1, "GT": 2, "GL": 3}
ARMS = ("control",) + tuple("%s_%d" % (a, k) for k in KS for a in ("G0", "GT", "GL"))
JUDGED = ARMS[1:]
MINI = ("NZDCHF", "early")
CACHE = os.path.join(ROOT, "logs", "t667")
XC = ("episodes", "boosted_opens", "boosted_closed", "first_boost_tick", "opens_while_trig", "boosted_open_end", "first_trig_open_tick",
      "gate_opens", "first_gate_open_tick")
_f = R._f

NMAX = T.NMAX
SPR_PTS = T.SPR_PTS
VOL_NS = T.VOL_NS
GAP_MIN_PIPS = T.GAP_MIN_PIPS
GAP_PULL_PTS = T.GAP_PULL_PTS
GAP_EXTRA_PIPS = T.GAP_EXTRA_PIPS
LEVERAGE = T.LEVERAGE
_rha_nb = T._rha_nb
_r2 = T._r2
_tp_nb = T._tp_nb
_align_nb = T._align_nb


# ----------------------------------------------------------------------------- the kernel (t660's, carried; marked T-667)
def _gs_pair_py(tn, bid, ask, rng, spr, mod, hid, H, point, digits, C2, lot02, active,
             r_at, r_ofo, r_step, r_take, r_mi, b_step2, b_take2, b_mi2, STEP, TAKE, LOTS,
             use_vol, use_closed, use_spread, shared, fallback, ladder, align_b, vol_pts, comm, swR, swC, swpts2, t_end, out_c, mcount, ctr, fl, mg,
                STEPX, TAKEX, LOTSX, lot0x, mode, Kt, xc, tt, oe):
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
    bst = np.zeros(2, dtype=np.bool_)            # T-660: the side's live basket was opened while triggered (boosted)
    useL = mode == 3                              # T-667: GL = G0 + lot x2 on baskets opened while triggered
    useT = mode == 2                              # GT = G0 + take x2
    useS = False
    gate_off = mode >= 1                          # G0 (and GT, GL): the healthy side's NEW baskets ignore the ADX gate while the opposite side holds Kt+ knees
    byp = np.zeros(2, dtype=np.bool_)             # the live basket was opened through the bypassed gate
    trgd = np.zeros(2, dtype=np.bool_)            # the live basket was opened while the opposite side held Kt+ knees (any mode)
    r8 = np.full(2, -1, dtype=np.int64)           # tick at which the live basket first held KA / KB filled knees
    r12 = np.full(2, -1, dtype=np.int64)
    tprev = np.zeros(2, dtype=np.bool_)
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
                        TKr = TAKEX[s] if (useT and bst[s]) else TAKE[s]          # T-660: a boosted basket re-prices with the doubled take base
                        tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, s == 1, C2[s], TKr[take[s], n[s] + npd[s]], pipd, digits)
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
            TKs = TAKEX[s] if (useT and bst[s]) else TAKE[s]      # T-660: the boosted basket's tables (new baskets only)
            STs = STEPX[s] if (useS and bst[s]) else STEP[s]
            LTs = LOTSX[s] if (useL and bst[s]) else LOTS[s]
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
                    tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TKs[take[s], n[s] + npd[s]], pipd, digits)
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
                    out_c[s, m, 5] = (1.0 if trgd[s] else 0.0) + (2.0 if byp[s] else 0.0)     # T-667: bit 1 = opened while triggered, bit 2 = through the bypassed gate
                    out_c[s, m, 6] = r8[s]
                    out_c[s, m, 7] = r12[s]
                    if bst[s]:
                        xc[s, 2] += 1
                    bst[s] = False
                    byp[s] = False
                    trgd[s] = False
                    r8[s] = -1
                    r12[s] = -1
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
                    st = (STs[step[s], nl] * 10) * point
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
                                            si = (STs[step[s], lv] * 10) * point
                                            if ((cur - adj) if buy else (adj - cur)) < si:
                                                break
                                            cur = cur - si if buy else cur + si
                                            pp[s, npd[s]] = cur
                                            pl[s, npd[s]] = LTs[mi[s], lv - 1]
                                            plv[s, npd[s]] = lv
                                            npd[s] += 1
                                            lv += 1
                                        if npd[s] > r0:
                                            shf = (pp[s, npd[s] - 1] - adj) if buy else (adj - pp[s, npd[s] - 1])
                                            for q in range(r0, npd[s]):
                                                pp[s, q] = pp[s, q] - shf if buy else pp[s, q] + shf
                                            built = True
                                            ctr[s, 18] += 1
                                            tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TKs[take[s], n[s] + npd[s]], pipd, digits)
                            if not built:
                                k = n[s]
                                lo = LTs[mi[s], nl - 1]
                                op[s, k] = px
                                lt[s, k] = lo
                                ec[s, k] = _r2(lo * C * px * comm)
                                ot[s, k] = t
                                olv[s, k] = nl
                                n[s] = k + 1
                                L[s] += lo
                                W[s] += lo * px
                                if ladder and deep_pend:          # alignment A: the deepest member was a pending, now a market order
                                    _align_nb(s, n, op, olv, npd, pp, plv, buy, STs, step[s], point, digits)
                                    latch[s] = npd[s]
                                tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TKs[take[s], n[s] + npd[s]], pipd, digits)
                                ctr[s, 13] += 1
                                if (fallback or (ladder and pmode)) and ((b >= tp[s]) if buy else (a <= tp[s])):
                                    fc[s] = i + 2
                                    ctr[s, 16] += 1
                if ladder and align_b and not busy and npd[s] > 0 and latch[s] != npd[s] and olv[s, n[s] - 1] >= plv[s, npd[s] - 1]:
                    _align_nb(s, n, op, olv, npd, pp, plv, buy, STs, step[s], point, digits)     # alignment B (idle)
                    latch[s] = npd[s]
                    ctr[s, 20] += 1
                    tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TKs[take[s], n[s] + npd[s]], pipd, digits)
            # 4. a first order
            elif n[s] == 0 and t < t_end and not noreopen:
                if (not ofo) and not (gate_off and active[1 - s] and n[1 - s] >= Kt):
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
                        # T-660: the trigger is read at the open - the OPPOSITE side holds Kt or more filled knees (market orders,
                        # pending rungs not counted) at this instant of the tick loop; the basket keeps the boost to its close
                        if active[1 - s] and n[1 - s] >= Kt:
                            xc[s, 4] += 1
                            trgd[s] = True
                            if xc[s, 6] < 0:
                                xc[s, 6] = i
                            if mode != 0:
                                bst[s] = True
                                xc[s, 1] += 1
                                if xc[s, 3] < 0:
                                    xc[s, 3] = i
                        if not ofo:                  # T-667: this open exists only because the gate was bypassed
                            byp[s] = True
                            xc[s, 7] += 1
                            if xc[s, 8] < 0:
                                xc[s, 8] = i
                        TKs = TAKEX[s] if (useT and bst[s]) else TAKE[s]
                        lo = lot0x[s] if (useL and bst[s]) else lot02[s]
                        op[s, 0] = px
                        lt[s, 0] = lo
                        ec[s, 0] = _r2(lo * C * px * comm)
                        ot[s, 0] = t
                        olv[s, 0] = 1
                        n[s] = 1
                        npd[s] = 0
                        L[s] = lo
                        W[s] = lo * px
                        tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TKs[take[s], 1], pipd, digits)
                        b_open[s] = i
                        ctr[s, 14] += 1
            if n[s] >= KA and r8[s] < 0:
                r8[s] = i
            if n[s] >= KB and r12[s] < 0:
                r12[s] = i
            if last:
                mg[s, hid[i]] = C * W[s] / LEVERAGE
        # T-660: the trigger clock after both sides acted on this tick; side h is triggered while the opposite side holds Kt+ knees
        dur = tn[i + 1] - t if i + 1 < N else 0
        anyc = False
        for h in range(2):
            cnd = active[h] and active[1 - h] and n[1 - h] >= Kt
            if cnd:
                tt[h] += dur
                if not ofo:                          # T-667: triggered time the ADX gate (row trending) blocks first orders; [5 + h]: and the healthy side is flat
                    tt[3 + h] += dur
                    if n[h] == 0 and t < t_end:
                        tt[5 + h] += dur
                anyc = True
                if not tprev[h]:
                    xc[h, 0] += 1
            tprev[h] = cnd
        if anyc:
            tt[2] += dur
    for s in range(2):
        if bst[s] and n[s] > 0:
            xc[s, 5] += 1
        oe[s, 0] = b_open[s] if n[s] > 0 else -1          # T-667: the basket still open at the end of the tape
        oe[s, 1] = r8[s]
        oe[s, 2] = r12[s]
        oe[s, 3] = n[s]
        oe[s, 4] = 1 if trgd[s] else 0
        oe[s, 5] = 1 if byp[s] else 0
    return 0


try:
    import numba
    _gs_pair_nb = numba.njit(cache=False, nogil=True)(_gs_pair_py)
except Exception:                                    # numba absent: interpreted (slow, the self-test only)
    _gs_pair_nb = None


def gs_run(tp: dict, geo: dict, rows: dict, flags: dict, mode: int, kt: int, use_numba: bool = True) -> tuple:
    """t660.hs_run's marshalling for the kernel above. runs[side] = the t653 keys plus kind (bit 1 = opened while triggered, bit 2 = through
    the bypassed gate), r8 / r12 (tick at which the basket first held 8 / 12 filled knees), oe (the basket still open at the end: open tick,
    r8, r12, knees, triggered, bypassed) and xc. info = trigger / blocked nanoseconds."""
    f = _gs_pair_nb if (use_numba and _gs_pair_nb is not None) else _gs_pair_py
    gs = [geo.get(s) for s in ORDER]
    act = np.array([g is not None for g in gs], dtype=np.bool_)
    ref = next(g for g in gs if g is not None)
    gs = [g if g is not None else ref for g in gs]
    rs = [rows.get(s) or rows.get("long") or rows.get("short") for s in ORDER]
    r_at, r_ofo = rs[0]["at"], rs[0]["ofo"]
    for r in rs:
        if not np.array_equal(r["at"], r_at) or not np.array_equal(r["ofo"], r_ofo):
            raise ValueError("the two sides' rows must share stamps")
    S = max(g["STEP"].shape[0] for g in gs)
    KK = max(g["TAKE"].shape[0] for g in gs)
    STEP = T._pad([g["STEP"] for g in gs], (2, S, NMAX + 2), np.int64)
    TAKE = T._pad([g["TAKE"] for g in gs], (2, KK, NMAX + 1), np.int64)
    STEPX = T._pad([g["STEPX"] for g in gs], (2, S, NMAX + 2), np.int64)
    TAKEX = T._pad([g["TAKEX"] for g in gs], (2, KK, NMAX + 1), np.int64)
    LOTS = np.stack([g["LOTS"] for g in gs])
    LOTSX = np.stack([g["LOTSX"] for g in gs])
    swC = np.stack([g["swC"] for g in gs])
    cap = min(tp["N"] // 2 + 16, 4000000)
    out_c = np.zeros((2, cap, 8))
    mcount = np.zeros(2, dtype=np.int64)
    ctr = np.zeros((2, len(T.CTR)), dtype=np.int64)
    fl = np.zeros((2, int(tp["H"])))
    mg = np.zeros((2, int(tp["H"])))
    xc = np.zeros((2, len(XC)), dtype=np.int64)
    xc[:, 3] = -1
    xc[:, 6] = -1
    xc[:, 8] = -1
    tt = np.zeros(7, dtype=np.int64)
    oe = np.full((2, 6), -1, dtype=np.int64)
    f(tp["tn"], tp["bid"], tp["ask"], tp["rng"], tp["spr"], tp["mod"], tp["hid"], int(tp["H"]), tp["point"], int(tp["digits"]),
      np.array([g["C"] for g in gs]), np.array([g["lot0"] for g in gs]), act, r_at, r_ofo,
      np.stack([r["step"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["take"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["mi"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.array([g["b_step"] for g in gs], dtype=np.int64), np.array([g["b_take"] for g in gs], dtype=np.int64),
      np.array([g["b_mi"] for g in gs], dtype=np.int64), STEP, TAKE, LOTS, bool(flags["vol"]), bool(flags["closed"]), bool(flags["vol"]),
      bool(flags.get("shared", False)), bool(flags.get("fallback", False)), bool(flags.get("ladder", False)),
      bool(flags.get("align_b", True)), int(flags.get("vol_pts", T.VOL_PTS)), float(flags.get("comm", T.COMM)), ref["swR"], swC,
      np.array([g["swpts"] for g in gs]), tp["t_end"], out_c, mcount, ctr, fl, mg,
      STEPX, TAKEX, LOTSX, np.array([g["lot0x"] for g in gs]), int(mode), int(kt), xc, tt, oe)
    if int(mcount.max()) >= cap:
        raise RuntimeError("basket buffer full (%d)" % cap)
    out = {}
    for kk, s in enumerate(ORDER):
        if not act[kk]:
            continue
        c = out_c[kk, :mcount[kk]]
        out[s] = {"open": c[:, 0].astype(np.int64), "close": c[:, 1].astype(np.int64), "levels": c[:, 2].astype(np.int64), "profit": c[:, 3].copy(),
                  "gaps": c[:, 4].astype(np.int64), "kind": c[:, 5].astype(np.int64), "r8": c[:, 6].astype(np.int64),
                  "r12": c[:, 7].astype(np.int64), "oe": [int(x) for x in oe[kk]], "fl": fl[kk], "mg": mg[kk],
                  "ctr": dict(zip(T.CTR, (int(x) for x in ctr[kk]))), "xc": dict(zip(XC, (int(x) for x in xc[kk])))}
        del c
    del out_c
    span = int(tp["tn"][-1] - tp["tn"][0]) if tp["N"] > 1 else 0
    info = {"trig_ns": {"short": int(tt[0]), "long": int(tt[1])}, "union_ns": int(tt[2]), "span_ns": span,
            "adx_ns": {"short": int(tt[3]), "long": int(tt[4])}, "adx_flat_ns": {"short": int(tt[5]), "long": int(tt[6])}}
    return out, info


# ----------------------------------------------------------------------------- step 1: the direct measure
def day_atr(tp: dict) -> tuple:
    """(unique day numbers, ATR before each day): the mean true range of the 14 TRADING days before that day (mid price)."""
    mid = (tp["bid"] + tp["ask"]) / 2.0
    ud, first = np.unique(tp["tn"] // DAY, return_index=True)
    hi = np.maximum.reduceat(mid, first)
    lo = np.minimum.reduceat(mid, first)
    cl = mid[np.append(first[1:] - 1, mid.size - 1)]
    pc = np.concatenate(([mid[0]], cl[:-1]))
    tr = np.maximum(hi, pc) - np.minimum(lo, pc)
    cs = np.concatenate(([0.0], np.cumsum(tr)))
    atr = np.full(ud.size, np.nan)
    if ud.size > 14:
        d = np.arange(14, ud.size)
        atr[d] = (cs[d] - cs[d - 14]) / 14.0
    return ud, atr


def fwd_moves(tp: dict, ticks, signs, ud, atr) -> np.ndarray:
    """[n, len(HOR)]: signs x (mid at the first tick >= moment + h days - mid at the moment) / ATR; NaN past the tape end or without an ATR."""
    tn = tp["tn"]
    mid = (tp["bid"] + tp["ask"]) / 2.0
    N = tn.size
    ticks = np.asarray(ticks, dtype=np.int64)
    signs = np.asarray(signs, dtype=float)
    out = np.full((ticks.size, len(HOR)), np.nan)
    if ticks.size == 0:
        return out
    a = atr[np.searchsorted(ud, tn[ticks] // DAY)]
    for j, h in enumerate(HOR):
        idx = np.searchsorted(tn, tn[ticks] + h * DAY)
        ok = (idx < N) & (a > 0)
        mv = signs * (mid[np.minimum(idx, N - 1)] - mid[ticks])
        out[ok, j] = mv[ok] / a[ok]
    return out


def episode_list(runs: dict, K: int) -> list:
    """(side, reach tick, close tick or -1 = open at the end, knees at close, open tick) of every basket that held K filled knees, by reach."""
    key, col = ("r8", 1) if K == KA else ("r12", 2)
    out = []
    for s in ORDER:
        r = runs[s]
        m = r[key] >= 0
        for o, c, lv, rc in zip(r["open"][m], r["close"][m], r["levels"][m], r[key][m]):
            out.append((s, int(rc), int(c), int(lv), int(o)))
        oe = r["oe"]
        if oe[0] >= 0 and oe[col] >= 0:
            out.append((s, int(oe[col]), -1, int(oe[3]), int(oe[0])))
    return sorted(out, key=lambda e: e[1])


def leaders(eps: list, tn) -> list:
    """Clusters per side: an episode whose reach lies within 20 days of the cluster's first reach joins it; the first of a cluster leads."""
    out = []
    for s in ORDER:
        start = None
        for e in eps:
            if e[0] != s:
                continue
            if start is None or tn[e[1]] - start >= 20 * DAY:
                out.append(e)
                start = tn[e[1]]
    return sorted(out, key=lambda e: e[1])


def _stat(x: np.ndarray):
    x = x[~np.isnan(x)]
    if x.size == 0:
        return None
    return {"n": int(x.size), "mean": float(x.mean()), "med": float(np.median(x)), "share": float((x > 0).mean())}


def s1_leg(tp: dict, runs: dict, K: int, seed: int) -> dict:
    """STEP 1a for one leg-era and one K: leaders' adverse forward moves and the placebo."""
    tn, hid = tp["tn"], tp["hid"]
    N = tn.size
    eps = episode_list(runs, K)
    ud, atr = day_atr(tp)
    bad = np.zeros(int(tp["H"]), dtype=bool)
    for e in eps:
        bad[hid[e[1]]: hid[e[2] if e[2] >= 0 else N - 1] + 1] = True
    how = (tp["hour_s"] // 3600) % 168
    lead = leaders(eps, tn)
    sg = {"short": 1.0, "long": -1.0}
    ticks = [e[1] for e in lead]
    signs = [sg[e[0]] for e in lead]
    mv = fwd_moves(tp, ticks, signs, ud, atr)
    rng = np.random.default_rng(seed)
    pt, ps, miss = [], [], 0
    for e in lead:
        hh = hid[e[1]]
        cands = np.nonzero((how == how[hh]) & ~bad)[0]
        if cands.size == 0:
            miss += 1
            continue
        pick = rng.choice(cands, NPLAC, replace=True)
        pt.extend(np.searchsorted(hid, pick).tolist())
        ps.extend([sg[e[0]]] * NPLAC)
    pm = fwd_moves(tp, pt, ps, ud, atr)
    out = {"baskets": len(eps), "leaders": len(lead), "no_placebo": miss, "h": {}}
    for j, h in enumerate(HOR):
        a, p = _stat(mv[:, j]), _stat(pm[:, j]) if pm.size else None
        out["h"][str(h)] = {"ep": a, "pl": p, "excess": (a["mean"] - p["mean"]) if (a and p) else None}
    return out


def healthy_stats(tp: dict, runs: dict) -> dict:
    """STEP 1b: baskets opened while triggered against the rest (open-at-end baskets are not in either: no profit yet)."""
    tn = tp["tn"]
    acc = {"trig": [0, 0.0, 0.0, 0, 0], "rest": [0, 0.0, 0.0, 0, 0]}
    for s in ORDER:
        r = runs[s]
        days = (tn[r["close"]] - tn[r["open"]]) / DAY
        trg = (r["kind"] & 1) == 1
        for key, m in (("trig", trg), ("rest", ~trg)):
            a = acc[key]
            a[0] += int(m.sum())
            a[1] += float(r["profit"][m].sum())
            a[2] += float(days[m].sum())
            a[3] += int(r["levels"][m].sum())
            a[4] += int((r["levels"][m] >= KA).sum())
    return {k: {"n": v[0], "profit": v[1], "per_basket": v[1] / v[0] if v[0] else None, "per_day": v[1] / v[2] if v[2] > 0 else None,
                "knees": v[3] / v[0] if v[0] else None, "deep_share": v[4] / v[0] if v[0] else None, "days": v[2]} for k, v in acc.items()}


def gate_stats(info: dict) -> dict:
    """STEP 1c: triggered time, the share of it with the landed row trending, and of it with the healthy side flat."""
    tr = info["trig_ns"]["short"] + info["trig_ns"]["long"]
    return {"trig_share": info["union_ns"] / max(info["span_ns"], 1), "trig_hours": tr / 3.6e12,
            "adx_share": (info["adx_ns"]["short"] + info["adx_ns"]["long"]) / tr if tr else None,
            "adx_flat_share": (info["adx_flat_ns"]["short"] + info["adx_flat_ns"]["long"]) / tr if tr else None}


# ----------------------------------------------------------------------------- step 3: the ledger
def sick_class(runs: dict, sick: str, o: int, K: int) -> str:
    r = runs[sick]
    j = int(np.searchsorted(r["open"], o, side="right")) - 1
    if j >= 0 and r["close"][j] >= o:
        return "deeper" if r["levels"][j] >= K + 4 else "recovered"
    oe = r["oe"]
    if oe[0] >= 0 and oe[0] <= o:
        return "open_end"
    return "unknown"


def ledger(runs: dict, K: int) -> dict:
    """The healthy side's closed baskets opened while triggered, by how the sick basket live at that open ended: [count, profit]."""
    cl = {c: [0, 0.0] for c in ("recovered", "deeper", "open_end", "unknown")}
    for h in ORDER:
        sick = "long" if h == "short" else "short"
        r = runs[h]
        for i in np.nonzero((r["kind"] & 1) == 1)[0]:
            c = sick_class(runs, sick, int(r["open"][i]), K)
            cl[c][0] += 1
            cl[c][1] += float(r["profit"][i])
    return cl


def worst_hour(tp: dict, runs: dict):
    """The hour of the lowest floating of a healthy side's triggered basket (the basket's own hours only), by date."""
    best = None
    hid = tp["hid"]
    for h in ORDER:
        sick = "long" if h == "short" else "short"
        r = runs[h]
        m = np.zeros(int(tp["H"]), dtype=bool)
        for i in np.nonzero((r["kind"] & 1) == 1)[0]:
            m[hid[r["open"][i]]: hid[r["close"][i]] + 1] = True
        oe = r["oe"]
        if oe[0] >= 0 and oe[4] == 1:
            m[hid[oe[0]]:] = True
        if not m.any():
            continue
        f = np.where(m, r["fl"], np.inf)
        k = int(np.argmin(f))
        if f[k] < 0 and (best is None or f[k] < best["fl"]):
            best = {"fl": float(f[k]), "side": h, "date": R._ts(int(tp["hour_s"][k]) * 10 ** 9), "other_fl": float(runs[sick]["fl"][k])}
    return best


def proof(tp: dict, rows: dict, ctl: dict, arm: dict, mode: int) -> dict:
    """The arm's first difference from the control must not come before its first changed decision: the first bypassed open (G0), or the
    first open while triggered (GT, GL: the boost starts there) if that is earlier. The bypassed open itself must sit in a trending row
    and the control must have no basket opened at that tick."""
    xs = [arm[s]["xc"] for s in ORDER]
    g = [x["first_gate_open_tick"] for x in xs if x["first_gate_open_tick"] >= 0]
    b = [x["first_boost_tick"] for x in xs if x["first_boost_tick"] >= 0]
    fg = min(g) if g else None
    fb = min(g + (b if mode >= 2 else [])) if (g or (mode >= 2 and b)) else None
    dv = R.first_divergence(tp, ctl, arm)
    if fb is None:
        same, why = R.identical(ctl, arm)
        return {"ok": bool(same and dv is None), "why": "no changed decision; arm = control: %s" % why, "first_gate": None, "divergence": dv}
    hb = int(tp["hid"][fb])
    j = int(np.searchsorted(rows["at"], fg, side="right")) - 1 if fg is not None else -1
    trending = bool(fg is not None and j >= 0 and rows["ofo"][j] == 0)
    cl_set = set(int(x) for s in ORDER for x in ctl[s]["open"].tolist())
    ctl_open = bool(fg is not None and int(fg) in cl_set)
    ok_ev = dv is None or min(x[0] for x in (dv["control"], dv["arm"]) if x) >= fb
    fh = None
    for s in ORDER:
        for key in ("fl", "mg"):
            d = np.nonzero(ctl[s][key] != arm[s][key])[0]
            if d.size and (fh is None or d[0] < fh):
                fh = int(d[0])
    ok_h = fh is None or fh >= hb
    ok_g = (fg is None) or (trending and not (fg == fb and ctl_open))   # a boost (GT, GL) may change the path before the first bypassed open
    return {"ok": bool(ok_ev and ok_h and ok_g), "first_gate": R._ts(tp["tn"][fg]) if fg is not None else None,
            "first_change": R._ts(tp["tn"][fb]), "row_trending_at_first_gate": trending, "control_opened_at_that_tick": bool(ctl_open),
            "divergence": dv, "first_hour_diff": R._ts(int(tp["hour_s"][fh]) * 10 ** 9) if fh is not None else None,
            "why": "first changed decision %s (bypassed open in a trending row: %s; control opened a basket at that tick: %s); first differing "
                   "closing event not before it: %s; first differing hour not before its hour: %s" % (
                       R._ts(tp["tn"][fb]), trending, ctl_open, ok_ev, ok_h)}


# ----------------------------------------------------------------------------- one cell
def _seed(sym: str, era: str, K: int) -> int:
    import zlib
    return SEED * 1000 + K + zlib.crc32(("%s%s" % (sym, era)).encode()) % 100000


def cell(sym: str, era: str, views, log=print, arms=ARMS, pre=None, tag: str = "") -> dict:
    t0 = time.time()
    src, tp, real = pre if pre is not None else H.load_inputs(sym, era, views, log)
    years = (T._s(src["b"]) - T._s(src["a"])) / T.YEAR
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rowsd, geod = {}, {}
    for side in T.SIDES:
        rowsd[side] = T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True)
        geod[side] = H.side_geo_x(tp, src["cfg"], side, rowsd[side])
    C = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "years": years, "ticks": tp["N"], "cinfo": tp["cinfo"], "arms": {}, "ctl": {},
         "real": {k: v for k, v in real.items() if k not in ("opens", "closed", "worst")}}
    ref = T.pair_run(tp, geod, rowsd, fl2)
    ctl = {}
    legs = {}
    for K in KS:
        ts = time.time()
        runs, info = gs_run(tp, geod, rowsd, fl2, 0, K)
        ctl[K] = runs
        if K == KA:
            ok, why = R.identical(ref, runs)
            ex = T.exact_match(tp, runs, real)
            mo0 = T.money(T.toy_leg(tp, runs), years)
            toy = {"income": mo0["income"], "floor": mo0["floor"], "baskets": sum(int(r["close"].size) for r in runs.values())}
            C["check"] = {"t653_identical": ok, "t653_why": why, "exact": ex, "gap": T.gaps(toy, real), "toy": toy,
                          "doc": {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"], "orders": real["orders"]}}
            leg = T.toy_leg(tp, runs)
            mo = R.money_of(leg, years)
            C["arms"]["control"] = {"money": mo, "stats": H.run_stats(runs)}
            legs["control"] = leg
        else:
            same, why = R.identical(ctl[KA], runs)
            C["check"]["k12_same_paths"] = bool(same)
        C["ctl"][str(K)] = {"s1": s1_leg(tp, runs, K, _seed(sym, era, K)), "s1b": healthy_stats(tp, runs), "s1c": gate_stats(info),
                            "ledger": ledger(runs, K), "worst": worst_hour(tp, runs)}
        log("[t667] %s %s control K=%d: leaders %d (baskets %d), trigger share %.3f, ADX-blocked share of it %s (%.0f s)" % (
            sym, era, K, C["ctl"][str(K)]["s1"]["leaders"], C["ctl"][str(K)]["s1"]["baskets"], C["ctl"][str(K)]["s1c"]["trig_share"],
            _f(C["ctl"][str(K)]["s1c"]["adx_share"]), time.time() - ts))
    del ref
    ck = C["check"]
    C["valid"] = bool(ck["t653_identical"] and ck["k12_same_paths"] and ck["gap"]["income"] <= 0.001 and ck["gap"]["floor"] <= 0.001
                      and ck["gap"]["cycles"] <= 0.001)
    log("[t667] %s %s CONTROL CHECK: t653 kernel %s; K=12 control same paths %s; income %.0f / %.0f floor %.0f / %.0f cycles %d / %d -> %s" % (
        sym, era, ck["t653_why"], ck["k12_same_paths"], ck["toy"]["income"], real["income"], ck["toy"]["floor"], real["floor"],
        ck["toy"]["baskets"], real["cycles"], "judged" if C["valid"] else "NOT JUDGED"))
    for name in arms:
        if name == "control":
            continue
        a, K = name.split("_")
        K = int(K)
        ts = time.time()
        runs, info = gs_run(tp, geod, rowsd, fl2, MODE[a], K)
        leg = T.toy_leg(tp, runs)
        mo = R.money_of(leg, years)
        gk = [kk for kk in ORDER]
        gb = [(int(r["profit"][(r["kind"] & 2) == 2].size), float(r["profit"][(r["kind"] & 2) == 2].sum())) for r in (runs[s] for s in gk)]
        rec = {"money": mo, "stats": H.run_stats(runs), "gate_opens": sum(runs[s]["xc"]["gate_opens"] for s in ORDER),
               "gate_closed": [sum(x[0] for x in gb), sum(x[1] for x in gb)],
               "proof": proof(tp, rowsd["short"], ctl[K], runs, MODE[a]), "ledger": ledger(runs, K), "worst": worst_hour(tp, runs),
               "s1c": gate_stats(info)}
        rec["word"] = R.word(C["arms"]["control"]["money"], mo)
        rec["half"] = R.half_moved(C["arms"]["control"]["money"], mo)
        C["arms"][name] = rec
        legs[name] = leg
        log("[t667] %s %s %-6s income %.0f floor %.0f yearly %s orders %d | gate opens %d (closed %d, booked %.0f) | proof %s (%.0f s)" % (
            sym, era, name, mo["income"], mo["floor"], _f(mo["yearly"]), rec["stats"]["orders"], rec["gate_opens"], rec["gate_closed"][0],
            rec["gate_closed"][1], rec["proof"]["ok"], time.time() - ts))
        del runs
    C["seconds"] = time.time() - t0
    os.makedirs(CACHE, exist_ok=True)
    with io.open(os.path.join(CACHE, "cell%s_%s_%s.json" % (tag, sym, era)), "w", encoding="utf-8") as f:
        json.dump(C, f, ensure_ascii=False, indent=1, default=str)
    with gzip.open(os.path.join(CACHE, "legs%s_%s_%s.json.gz" % (tag, sym, era)), "wt", encoding="utf-8") as f:
        json.dump(legs, f)
    log("[t667] %s %s done in %.0f s" % (sym, era, C["seconds"]))
    del tp, ctl
    return C


def load_cells(syms=LIVE, eras=ERAS, tag: str = "") -> dict:
    out = {}
    for sym in syms:
        for era in eras:
            p = os.path.join(CACHE, "cell%s_%s_%s.json" % (tag, sym, era))
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(sym, era)] = json.load(f)
    return out


def load_legs(sym, era) -> dict:
    with gzip.open(os.path.join(CACHE, "legs_%s_%s.json.gz" % (sym, era)), "rt", encoding="utf-8") as f:
        d = json.load(f)
    for leg in d.values():
        leg["hours"] = [tuple(h) for h in leg["hours"]]
        leg["cycles"] = [tuple(c) for c in leg["cycles"]]
    return d


# ----------------------------------------------------------------------------- verdicts
def judge(C: dict) -> dict:
    import leg_or_law as LL
    out = {}
    for arm in JUDGED:
        for era in ERAS + ("all",):
            eff = {}
            for (sym, e), c in C.items():
                if (era != "all" and e != era) or not c["valid"] or arm not in c["arms"]:
                    continue
                p, a = c["arms"]["control"]["money"], c["arms"][arm]["money"]
                if p["yearly"] is None or a["yearly"] is None:
                    continue
                eff.setdefault(sym, []).append(a["yearly"] - p["yearly"])
            eff = {s: float(np.mean(v)) for s, v in eff.items()}
            out[(arm, era)] = LL.judge(eff, material=MATERIAL, name="%s %s" % (arm, era)) if len(eff) >= 3 else \
                {"verdict": "fewer than 3 legs (%d) - no word" % len(eff), "effects": eff}
    return out


def judge_s1(C: dict) -> dict:
    """Per K, horizon and era: leg_or_law on the excess (mean adverse move of the leaders minus the placebo mean, in ATR) per leg."""
    import leg_or_law as LL
    out = {}
    for K in KS:
        for h in HOR:
            for era in ERAS:
                eff = {}
                for (sym, e), c in C.items():
                    if e != era or not c["valid"]:
                        continue
                    x = c["ctl"][str(K)]["s1"]["h"][str(h)]["excess"]
                    if x is not None:
                        eff[sym] = x
                out[(K, h, era)] = LL.judge(eff, material=MAT_ATR, name="K%d %dd %s" % (K, h, era)) if len(eff) >= 3 else \
                    {"verdict": "fewer than 3 legs (%d)" % len(eff), "effects": eff}
    return out


def portfolio(C: dict) -> dict:
    import t508_floor_levers as F
    out = {}
    for era in ERAS:
        ks = [k for k in C if k[1] == era and C[k]["valid"]]
        if len(ks) < 2:
            continue
        legs = {k: load_legs(*k) for k in ks}
        years = C[ks[0]]["years"]
        row = {arm: R.money_of(F._joint_leg([legs[k][arm] for k in ks]), years) for arm in ARMS}
        for arm in ARMS:
            row[arm]["orders"] = sum(C[k]["arms"][arm]["stats"]["orders"] for k in ks)
        for arm in JUDGED:
            row[arm]["word"] = R.word(row["control"], row[arm])
            row[arm]["half"] = R.half_moved(row["control"], row[arm])
        row["n"] = len(ks)
        out[era] = row
    return out


def _law(w: str) -> bool:
    return w.startswith("ЗАКОН")


def ledger_sum(C: dict, era: str, arm: str) -> dict:
    """Sum over the valid legs of an era: the arm's class profits minus the control's (same K), the terminal floating and closed deltas."""
    K = arm.split("_")[1]
    out = {"cls": {c: [0, 0.0, 0, 0.0] for c in ("recovered", "deeper", "open_end", "unknown")}, "closed": 0.0, "terminal": 0.0, "legs": 0}
    for (sym, e), c in C.items():
        if e != era or not c["valid"] or arm not in c["arms"]:
            continue
        lc, la = c["ctl"][K]["ledger"], c["arms"][arm]["ledger"]
        for k in out["cls"]:
            out["cls"][k][0] += la[k][0]
            out["cls"][k][1] += la[k][1]
            out["cls"][k][2] += lc[k][0]
            out["cls"][k][3] += lc[k][1]
        mc, ma = c["arms"]["control"]["money"], c["arms"][arm]["money"]
        out["closed"] += ma["closed"] - mc["closed"]
        out["terminal"] += ma["terminal"] - mc["terminal"]
        out["legs"] += 1
    return out


# ----------------------------------------------------------------------------- predictions (docs/tasks.yaml T-667 predict_1105, written 05.11.2026 11:14 before any number)
PRED = [("M1", 0.60, "the price after the sick side reaches K keeps going against it beyond the placebo on at most 2 of 7 legs at K=8 and on at least 3 of 7 at K=12, on early and mid"),
        ("M2", 0.65, "the ADX gate blocks the healthy side's opens during at least 30 percent of triggered time on most leg-eras"),
        ("M3", 0.60, "G0, GT, GL raise the 7-leg income on early and mid, but the floor rises more, so the yearly ratio loses to the control on at least 2 eras of 3"),
        ("M4", 0.70, "no arm gets ЗАКОН on both early and mid"),
        ("M5", 0.55, "split by how the sick episode ended, the extra income earned while the trend continued is smaller than the extra loss on reversals on at least 2 eras of 3")]


def score(C: dict, J: dict, P: dict, JS: dict) -> list:
    """The scoring conventions are fixed HERE, at scoring time, and printed with the verdicts (the prediction text leaves them open)."""
    out = []
    # M1: a leg 'continues' when its mean excess over the placebo at 5 days exceeds 0.10 ATR; counted per K on early and mid
    cnt = {}
    for K in KS:
        for era in ("early", "mid"):
            cnt[(K, era)] = sum(1 for (s, e), c in C.items() if e == era and c["valid"]
                                and (c["ctl"][str(K)]["s1"]["h"]["5"]["excess"] or 0.0) > MAT_ATR)
    m1 = all(cnt[(8, e)] <= 2 and cnt[(12, e)] >= 3 for e in ("early", "mid"))
    out.append(("M1", "HIT" if m1 else "MISS", "legs continuing beyond the placebo at 5 days (excess > %.2f ATR): K=8 early %d mid %d (need <= 2 both); K=12 early %d mid %d "
                "(need >= 3 both)" % (MAT_ATR, cnt[(8, "early")], cnt[(8, "mid")], cnt[(12, "early")], cnt[(12, "mid")])))
    # M2: blocked share of triggered time >= 0.30 on most (11 of 21) leg-eras
    parts, hit = [], None
    for K in KS:
        v = [c["ctl"][str(K)]["s1c"]["adx_share"] for c in C.values() if c["valid"] and c["ctl"][str(K)]["s1c"]["adx_share"] is not None]
        n30 = sum(1 for x in v if x >= 0.30)
        parts.append("K=%d: %d of %d leg-eras >= 0.30 (median %s)" % (K, n30, len(v), _f(float(np.median(v)) if v else None, 2)))
        if K == KA:
            hit = n30 * 2 > len(v)
    out.append(("M2", "HIT" if hit else "MISS", "; ".join(parts) + " (scored on K=8; most = more than half)"))
    # M3 / M5 per arm
    ok3, ok5, rows3, rows5 = 0, 0, [], []
    for arm in JUDGED:
        up = all(P[e][arm]["income"] > P[e]["control"]["income"] for e in ("early", "mid") if e in P)
        lose = sum(1 for e in ERAS if e in P and (P[e][arm]["yearly"] if P[e][arm]["yearly"] is not None else -9) < (P[e]["control"]["yearly"] if P[e]["control"]["yearly"] is not None else -9))
        flo = sum(1 for e in ERAS if e in P and P[e][arm]["floor"] > P[e]["control"]["floor"])
        a3 = up and lose >= 2
        ok3 += int(a3)
        rows3.append("%s: income up on early and mid %s, yearly below control on %d of 3 eras, floor up on %d of 3 -> %s" % (arm, up, lose, flo, "yes" if a3 else "no"))
        n5 = 0
        for e in ERAS:
            L = ledger_sum(C, e, arm)
            gain = sum(L["cls"][k][1] - L["cls"][k][3] for k in ("deeper", "open_end"))
            rev = -min(0.0, L["cls"]["recovered"][1] - L["cls"]["recovered"][3]) - min(0.0, L["terminal"])
            n5 += int(gain < rev)
        a5 = n5 >= 2
        ok5 += int(a5)
        rows5.append("%s: trend-class gain < reversal loss on %d of 3 eras -> %s" % (arm, n5, "yes" if a5 else "no"))
    out.append(("M3", "HIT" if ok3 >= 4 else "MISS", "an arm satisfies M3 when it raises the 7-leg income on early and mid AND its yearly ratio is below the control on >= 2 of 3 eras; "
                "M3 hit = at least 4 of 6 arms satisfy it (%d do). %s" % (ok3, " | ".join(rows3))))
    law2 = [arm for arm in JUDGED if _law(J[(arm, "early")]["verdict"]) and _law(J[(arm, "mid")]["verdict"])]
    out.append(("M4", "HIT" if not law2 else "MISS", "arms with ЗАКОН on both early and mid: %s" % (", ".join(law2) or "none")))
    out.append(("M5", "HIT" if ok5 >= 4 else "MISS", "trend gain = class profit delta of the sick baskets that went deeper (K+4) or stayed open; reversal loss = the loss side of the "
                "recovered-class delta plus the loss side of the terminal floating delta (the floating damage of a reversal mostly lands in the floor, shown beside); an arm "
                "satisfies M5 when gain < loss on >= 2 of 3 eras; M5 hit = at least 4 of 6 arms (%d do). %s" % (ok5, " | ".join(rows5))))
    return out


# ----------------------------------------------------------------------------- rendering
def _key(kv):
    return (ERAS.index(kv[0][1]), LIVE.index(kv[0][0]))


def vt_rows(c: dict) -> list:
    rows = []
    d1 = c["window"][1]
    for arm in ARMS:
        a = c["arms"].get(arm)
        if a is None:
            continue
        m = a["money"]
        cyc = [{"profit": m["closed"], "closed": True, "close_time": d1}, {"profit": m["terminal"], "closed": False, "open_time": ""}]
        rows.append((arm, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": a["stats"]["orders"],
                           "cycles": a["stats"]["baskets"]}, cyc))
    return rows


def _x(v, nd=2):
    return "   -  " if v is None else ("%+*.*f" % (6, nd, v))


def _h(d, key, nd=2):
    return _x(d[key], nd) if d else "   -  "


def mini_lines(c) -> list:
    if c is None:
        return ["(the mini-run cell is not in the cache)"]
    out = []
    ck = c["check"]
    out.append("control check: t653's own kernel %s; K=12 control follows the same paths %s; engine document income %.0f / floor %.0f / cycles %d, control %.0f / %.0f / %d; "
               "exact baskets %d of %d" % (ck["t653_why"], ck.get("k12_same_paths"), ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["toy"]["income"],
                                           ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"]))
    for arm, a in c["arms"].items():
        if arm == "control":
            continue
        p = a["proof"]
        dv = p.get("divergence")
        out.append("%s: gate-bypassed opens %d (closed %d, booked %.0f); first bypassed open %s, the landed row there trending: %s, the control opened a basket at that tick: %s; "
                   "first differing closing event (close tick, side, open tick, levels, profit, kind) control %s, arm %s; first differing hour %s -> %s" % (
                       arm, a["gate_opens"], a["gate_closed"][0], a["gate_closed"][1], p.get("first_gate"), p.get("row_trending_at_first_gate"),
                       p.get("control_opened_at_that_tick"), tuple(dv["control"]) if dv and dv["control"] else "-", tuple(dv["arm"]) if dv and dv["arm"] else "-",
                       p.get("first_hour_diff"), "PROOF OK" if p["ok"] else "PROOF FAILED"))
        out.append("  " + p["why"])
    return out


def render(C: dict, mini=None, stamp: str = "") -> str:
    import verdict_table as VT
    import leg_or_law as LL
    J = judge(C)
    JS = judge_s1(C)
    P = portfolio(C)
    S = score(C, J, P, JS)
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t667_greedy_side.py --report, %s (by date); imports scripts/t653_toy_fidelity.py (not edited): sources, tape_inputs, build_rows, pair_run" % stamp)
    A("  (the bit-identity reference), toy_leg, real_row, exact_match, gaps; scripts/t660_healthy_side.py (not edited): side_geo_x tables, load_inputs, run_stats; the kernel is")
    A("  t660's carried into the script with the gate-bypass rule and the reach / ledger recorders (mode 0 pinned to t653 bit for bit on every cell); scripts/t640_replica.py")
    A("  (identity check, money_of = t508 measure with the piggy floor t354 piggy_capital on t268 withdrawal_machine mode tp, word / half_moved, first_divergence);")
    A("  scripts/leg_or_law.py, scripts/verdict_table.py; cells logs/t667/cell_*.json. Tie band %.2f x |control yearly|, material %.2f (yearly) and %.2f (ATR)." % (TIE, MATERIAL, MAT_ATR))
    A("  Compute: run LOCALLY in ONE process (a download shares the machine, the farm has no numba).")
    A("T-667: GREEDY HEALTHY SIDE, THE TREND PREMISE - 7 legs x 3 eras on the faithful replica. Eras: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01,")
    A("  ours 2022-06-01..2026-07-15 (IN-SAMPLE for the champions - read early and mid first). A hypothetical EA feature: nothing goes live, the operator decides.")
    A("")
    A("0. CONTROL REPRODUCTION (mode 0 against t653's own kernel bit for bit; against the engine document within 0.1 percent; K=12 control must follow the K=8 paths)")
    A("leg     era   | t653 kernel    | doc income   floor cycles | control income   floor cycles | exact baskets   | gaps i/f/c        | K12 same | judged")
    for (sym, era), c in sorted(C.items(), key=_key):
        ck = c["check"]
        A("%-7s %-5s | %-14s | %10.0f %7.0f %6d | %14.0f %7.0f %6d | %5d of %5d | %.3f %.3f %.3f | %-8s | %s" % (
            sym, era, str(ck["t653_why"])[:14], ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["toy"]["income"], ck["toy"]["floor"],
            ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"], ck["gap"]["income"], ck["gap"]["floor"], ck["gap"]["cycles"],
            ck.get("k12_same_paths"), "yes" if c["valid"] else "NO"))
    A("")
    A("1a. THE FORWARD MOVE AFTER THE SICK SIDE FIRST HOLDS K FILLED KNEES (adverse direction, units of the leg's daily ATR; leaders = independent clusters, 20 days)")
    A("  columns per horizon: ep = mean of the leaders' moves, pl = the placebo mean (same hour of the week, no K+ basket on either side, %d draws per leader), exc = ep - pl;" % NPLAC)
    A("  5d adds the median, the share of leaders that continued (> 0) and the placebo's share; n = leaders measured at that horizon.")
    for K in KS:
        A("")
        A("K = %d" % K)
        A("leg     era   | baskets leaders | 1d    ep      pl     exc | 5d    ep      pl     exc    med  share plsh |  20d   ep      pl     exc | n(5d)")
        for (sym, era), c in sorted(C.items(), key=_key):
            s1 = c["ctl"][str(K)]["s1"]
            h1, h5, h20 = s1["h"]["1"], s1["h"]["5"], s1["h"]["20"]
            A("%-7s %-5s | %7d %7d |     %s %s %s |     %s %s %s %s %5s %5s |      %s %s %s | %s" % (
                sym, era, s1["baskets"], s1["leaders"], _h(h1["ep"], "mean"), _h(h1["pl"], "mean"), _x(h1["excess"]), _h(h5["ep"], "mean"), _h(h5["pl"], "mean"),
                _x(h5["excess"]), _h(h5["ep"], "med"), _f(h5["ep"]["share"], 2) if h5["ep"] else "-", _f(h5["pl"]["share"], 2) if h5["pl"] else "-",
                _h(h20["ep"], "mean"), _h(h20["pl"], "mean"), _x(h20["excess"]), h5["ep"]["n"] if h5["ep"] else 0))
        A("per-leg word (scripts/leg_or_law.py on the excess per leg, material %.2f ATR):" % MAT_ATR)
        for h in HOR:
            A("   %2dd: " % h + "; ".join("%s %s" % (era, JS[(K, h, era)]["verdict"]) for era in ERAS))
    A("")
    A("1b. THE HEALTHY SIDE'S BASKETS: opened while triggered (the opposite side holds K+ knees; in the control = the opens the ADX gate let through) against all the rest")
    A("  (rest includes the sick baskets themselves: its 8+ share is the base rate; baskets open at the end of the tape are in neither); per basket / per day held in account money")
    for K in KS:
        A("")
        A("K = %d" % K)
        A("leg     era   | trig: n  per basket  per day  knees  8+share | rest: n  per basket  per day  knees  8+share")
        for (sym, era), c in sorted(C.items(), key=_key):
            b = c["ctl"][str(K)]["s1b"]
            t, r = b["trig"], b["rest"]
            A("%-7s %-5s | %6d %10s %8s %6s %7s | %6d %10s %8s %6s %7s" % (
                sym, era, t["n"], _f(t["per_basket"], 2), _f(t["per_day"], 2), _f(t["knees"], 2), _f(t["deep_share"], 3), r["n"], _f(r["per_basket"], 2),
                _f(r["per_day"], 2), _f(r["knees"], 2), _f(r["deep_share"], 3)))
    A("")
    A("1c. THE ADX GATE IN TRIGGERED TIME (control): trigger share of the tape, share of triggered time with the landed row trending (no first order on either side),")
    A("  and of it the share with the healthy side flat (the gate is binding)")
    A("leg     era   | K=8: trig share hours  adx  adx&flat | K=12: trig share hours  adx  adx&flat")
    for (sym, era), c in sorted(C.items(), key=_key):
        g8, g12 = c["ctl"]["8"]["s1c"], c["ctl"]["12"]["s1c"]
        A("%-7s %-5s |       %9.4f %6.0f %5s %8s |        %9.4f %6.0f %5s %8s" % (
            sym, era, g8["trig_share"], g8["trig_hours"], _f(g8["adx_share"], 2), _f(g8["adx_flat_share"], 2), g12["trig_share"], g12["trig_hours"],
            _f(g12["adx_share"], 2), _f(g12["adx_flat_share"], 2)))
    A("")
    A("2. THE JUDGED MINI-RUN (run first, %s %s: arms G0 and GT at K=8)" % MINI)
    for x in mini_lines(mini):
        A("  " + x)
    A("")
    A("3. THE ARMS (6 fixed, no search). Gate-bypassed opens and the proof on every cell: bypassed opens > 0 means the changed path fired")
    A("leg     era   | arm    | gate opens  closed booked | proof | word  half   | income   floor yearly  | d income  d floor | orders")
    for (sym, era), c in sorted(C.items(), key=_key):
        m0 = c["arms"]["control"]["money"]
        A("%-7s %-5s | control |                           |       |              | %7.0f %7.0f %6s |                   | %6d" % (
            sym, era, m0["income"], m0["floor"], _f(m0["yearly"]), c["arms"]["control"]["stats"]["orders"]))
        for arm in JUDGED:
            a = c["arms"].get(arm)
            if a is None:
                continue
            m = a["money"]
            A("%-7s %-5s | %-6s | %10d %7d %6.0f | %-5s | %-5s %-6s | %7.0f %7.0f %6s | %+8.0f %+8.0f | %6d" % (
                sym, era, arm, a["gate_opens"], a["gate_closed"][0], a["gate_closed"][1], "ok" if a["proof"]["ok"] else "FAIL", a["word"], a["half"], m["income"],
                m["floor"], _f(m["yearly"]), m["income"] - m0["income"], m["floor"] - m0["floor"], a["stats"]["orders"]))
    A("")
    A("3a. WON / LOST / TIE / SPLIT per arm and era (leg-eras judged; half: which half moved on the non-tie ones)")
    for arm in JUDGED:
        parts = []
        for era in ERAS + ("all",):
            sel = [c["arms"][arm] for (s, e), c in C.items() if c["valid"] and (era == "all" or e == era) and arm in c["arms"]]
            ws = [a["word"] for a in sel]
            hm = [a["half"] for a in sel if a["word"] != "tie"]
            parts.append("%s %d/%d/%d/%d (half: income %d, floor %d)" % (era, ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split"), hm.count("income"), hm.count("floor")))
        A("   %-6s %s" % (arm, "; ".join(parts)))
    A("")
    A("3b. PER-LEG WORD (scripts/leg_or_law.judge; effect = arm yearly minus control yearly per leg; 'all' = mean over the leg's eras)")
    rows = [j for j in J.values() if "n_legs" in j]
    if rows:
        A(LL.render(rows))
    A("")
    A("4. THE 7-LEG ONE-ACCOUNT PORTFOLIO per arm and era (t508 _joint_leg, piggy rule). INCOME DELTA printed beside the FLOOR DELTA; reference, not the verdict")
    A("era   | arm    |  income   floor yearly orders |  d income    d floor  word  half")
    for era, row in P.items():
        for arm in ARMS:
            m = row[arm]
            ex = "" if arm == "control" else "| %+9.0f %+10.0f  %-5s %s" % (m["income"] - row["control"]["income"], m["floor"] - row["control"]["floor"], m["word"], m["half"])
            A("%-5s | %-6s | %7.0f %7.0f %6s %6d %s" % (era, arm, m["income"], m["floor"], _f(m["yearly"]), m["orders"], ex))
    A("")
    A("5. THE CATASTROPHE LEDGER. Class = how the sick basket that was live at the healthy basket's open ended: recovered (closed with < K+4 knees), deeper (closed after")
    A("   K+4 or more knees), open_end (still open at the window end). Cells: closed healthy baskets opened while triggered, n and booked profit, arm minus control.")
    A("   'other closed' = the closed-profit delta not in a class (paths after the first change); 'terminal' = delta of the terminal floating (baskets open at the end).")
    A("   Sums over the judged legs of the era. The floor delta of the same arm is in section 4 (the floating damage of a reversal lands in the floor).")
    A("era   | arm    | recovered dn  d profit | deeper dn  d profit | open_end dn  d profit | other closed | terminal | d income | d floor")
    for era in ERAS:
        for arm in JUDGED:
            Lg = ledger_sum(C, era, arm)
            cl = Lg["cls"]
            tot = sum(cl[k][1] - cl[k][3] for k in cl)
            pe = P.get(era)
            A("%-5s | %-6s | %12d %9.0f | %9d %9.0f | %11d %9.0f | %12.0f | %8.0f | %8.0f | %7.0f" % (
                era, arm, cl["recovered"][0] - cl["recovered"][2], cl["recovered"][1] - cl["recovered"][3], cl["deeper"][0] - cl["deeper"][2],
                cl["deeper"][1] - cl["deeper"][3], cl["open_end"][0] - cl["open_end"][2], cl["open_end"][1] - cl["open_end"][3], Lg["closed"] - tot, Lg["terminal"],
                (pe[arm]["income"] - pe["control"]["income"]) if pe else float("nan"), (pe[arm]["floor"] - pe["control"]["floor"]) if pe else float("nan")))
    A("")
    A("5a. THE WORST HOUR of the healthy side's triggered baskets per leg-era (lowest hourly floating of a basket opened while triggered; date of the tape hour; the sick side's")
    A("   floating at that hour in brackets). Arms at both K and the control beside.")
    for K in KS:
        A("")
        A("K = %d" % K)
        A("leg     era   | control               | G0                    | GT                    | GL")
        for (sym, era), c in sorted(C.items(), key=_key):
            def w(d):
                return "-" if not d else "%s %8.0f (%7.0f)" % (d["date"][:10], d["fl"], d["other_fl"])
            A("%-7s %-5s | %-21s | %-21s | %-21s | %-21s" % (sym, era, w(c["ctl"][str(K)]["worst"]), w(c["arms"].get("G0_%d" % K, {}).get("worst")),
                                                             w(c["arms"].get("GT_%d" % K, {}).get("worst")), w(c["arms"].get("GL_%d" % K, {}).get("worst"))))
    A("")
    A("6. PREDICTIONS (docs/tasks.yaml T-667 predict_1105, written 05.11.2026 11:14 before any number; the scoring conventions below are fixed at scoring time and printed)")
    pd_ = {p[0]: p for p in PRED}
    for cid, st, why in S:
        A("  %s p=%.2f %s: %s" % (cid, pd_[cid][1], st, pd_[cid][2]))
        A("      -> %s" % why)
    A("")
    A("7. CAVEATS BY KIND")
    for line in CAVEATS:
        A("  " + line)
    A("")
    A("8. THE ONE TABLE PER LEG-ERA (scripts/verdict_table.py; control = the replica; its words need a win under BOTH extremes of the cut)")
    for (sym, era), c in sorted(C.items(), key=_key):
        A("")
        A("## %s %s%s" % (sym, era, "" if c["valid"] else " (NOT JUDGED: the control check failed)"))
        A(VT.render(vt_rows(c), date_to=c["window"][1], deposit=1e12, title="%s %s, %s..%s" % (sym, era, c["window"][0], c["window"][1])).rstrip())
    return "\n".join(L) + "\n"


CAVEATS = [
    "ГРАНИЦА КОРПУСА: three eras of one tape per leg are the independent yearly observations there are; the leaders of one leg-era share dates and currencies with the other legs,",
    "  so 7 legs are fewer than 7 paths; 'ours' is in-sample for the champions.",
    "ГРАНИЦА КОРПУСА: the replica pays what the engine document paid (fills at bid / ask, commission, swap); a backtest does not know requotes or restart slippage.",
    "DEBT T-653: the replica's gaps to the engine document are held inside 0.1 percent on income, floor and cycles (section 0); a leg-era beyond it is not judged.",
    "ГРАНИЦА КОРПУСА: a cluster window of 20 days and a 14-day ATR are definitions chosen before any number; a different definition moves the counts, not the sign of a placebo gap.",
    "ГРАНИЦА КОРПУСА: the ledger class 'deeper' needs K+4 filled knees; at K=12 that is 16 knees and the ladder stops at 15, so the class is empty by construction at K=12 (only",
    "  'recovered' and 'open_end' carry K=12); 'other closed' absorbs every path change after the first difference (baskets that exist in one run and not in the other), so the",
    "  class deltas are an attribution of the baskets opened while triggered, not an accounting identity.",
    "Not an EA feature: nothing here is a recommendation for a set; six fixed arms, per leg first, the portfolio is reference.",
]


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    point = 1e-5
    # 1. day_atr and the forward move on a straight tape: 1 pip per hour for 40 days
    n = 40 * 24
    px = 1.0 + 0.0001 * np.arange(n)
    t0 = 10 ** 18 - (10 ** 18 % DAY)
    tn = t0 + np.arange(n, dtype=np.int64) * 3600 * 10 ** 9
    tpx = {"tn": tn, "bid": px, "ask": px}
    ud, atr = day_atr(tpx)
    check(np.isnan(atr[13]) and abs(atr[20] - 0.0024) < 1e-9, "ATR: NaN before 14 days, then the true range 24 pips a day = %.5f" % atr[20])
    mv_up = fwd_moves(tpx, [15 * 24 + 3], [1.0], ud, atr)
    mv_dn = fwd_moves(tpx, [15 * 24 + 3], [-1.0], ud, atr)
    check(np.allclose(mv_up[0], [1.0, 5.0, 20.0]) and np.allclose(mv_dn[0], [-1.0, -5.0, -20.0]), "forward move: 1 / 5 / 20 days = 1 / 5 / 20 ATR on a straight rising tape, sign flips the direction: %s" % mv_up[0])
    check(np.isnan(fwd_moves(tpx, [n - 5], [1.0], ud, atr)[0, 0]) and np.isnan(fwd_moves(tpx, [3], [1.0], ud, atr)[0, 0]), "no move past the tape end and none without an ATR")
    # 2. clusters: reaches 0, 5, 19, 21, 50 days on one side lead at 0, 21 (within 20 days of the FIRST, not of the previous), 50; the other side has its own
    tnc = np.arange(100, dtype=np.int64) * DAY
    eps = [("short", d, d + 1, 8, d) for d in (0, 5, 19, 21, 50)] + [("long", 6, 8, 9, 6)]
    ld = leaders(eps, tnc)
    check([(e[0], e[1]) for e in ld] == [("short", 0), ("long", 6), ("short", 21), ("short", 50)], "clusters: %s" % [(e[0], e[1]) for e in ld])
    # 3. the kernel on the scenario tape with a trending row from tick 8
    cfg = {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 0, "grid_level_base_buy": 6, "grid_level2_start_base_buy": 0,
           "grid_level2_add_pips_base_buy": 0, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0, "grid_stop_base_buy": 0,
           "take_proffit_base_pips_buy": 10, "take_proffit_level1_base_buy": 0, "take_proffit_level1_corr_base_buy": 0,
           "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 0, "take_proffit_level3_base_buy": 0,
           "take_proffit_level3_fix_pips_base_buy": 0, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0,
           "multi_lots_level2_start_base_buy": 0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level3_base_buy": 0,
           "multi_lots_level3_corr_base_buy": 0.0, "mult4_base_buy": 0, "mult4_add_base_buy": 0.0, "mult_stop_base_buy": 0,
           "max_lot_base_buy": 3.0, "max_open_orders_base_buy": 15, "lots_base_buy": 0.01}
    cfg.update({k.replace("_buy", "_sell"): v for k, v in list(cfg.items())})

    def mk(prices_bid, spread_pts=10, t0=10 ** 18, dt_ns=3600 * 10 ** 9):
        bid = np.array(prices_bid, dtype=float)
        ask = bid + spread_pts * point
        tn_ = t0 + np.arange(bid.size, dtype=np.int64) * dt_ns
        hours = tn_ // (3600 * 10 ** 9)
        uh, hid_ = np.unique(hours, return_inverse=True)
        return {"tn": tn_, "bid": bid, "ask": ask, "rng": T._m1_range(tn_, bid, point), "spr": np.full(bid.size, spread_pts, dtype=np.int64),
                "mod": ((tn_ // 60000000000) % 1440).astype(np.int64), "hid": hid_.astype(np.int64), "H": int(uh.size), "N": int(bid.size),
                "point": point, "digits": 5, "t_end": int(tn_[-1]) + 1, "hour_s": uh * 3600}

    def geo_for(side, rows):
        steps = {10} | set(int(x) for x in rows["step"][rows["ofo"] == 1])
        takes = {10} | set(int(x) for x in rows["take"][rows["ofo"] == 1])
        mis = {2001} | set(int(x) for x in rows["mi"][rows["ofo"] == 1])
        g0 = T.geometry(cfg, side, steps, takes, mis, 2.0)
        g0.update({"buy": side == "long", "C": 100000.0, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001,
                   "swR": np.zeros(0, dtype=np.int64), "swC": np.zeros(1), "swpts": 0.0})
        return H.add_x(g0, cfg, side, steps, takes, mis, 2.0)

    trend = {"at": np.array([8], dtype=np.int64), "ofo": np.array([0], dtype=np.int64), "step": np.array([10], dtype=np.int64),
             "take": np.array([10], dtype=np.int64), "mi": np.array([2001], dtype=np.int64), "n_rows": 1, "trend_rows": 1, "vr_med": None}
    flat = dict(adaptive=0, adx=0, vol=0, closed=0)
    pxs = [1.0000 - 0.0012 * k for k in range(10)] + [0.9907, 0.9870, 1.0100, 0.9800, 0.9800]
    tpk = mk(pxs)
    geo = {s: geo_for(s, trend) for s in T.SIDES}
    rws = {s: trend for s in T.SIDES}
    res = {}
    for mode in range(4):
        for nbx in (True, False):
            res[(mode, nbx)] = gs_run(tpk, geo, rws, flat, mode, 8, use_numba=nbx)
    for mode in range(4):
        a, b = res[(mode, True)][0], res[(mode, False)][0]
        same = all(np.array_equal(a[s][k], b[s][k]) for s in ORDER for k in ("open", "close", "levels", "profit", "kind", "r8", "r12", "fl", "mg")) and \
            all(a[s]["xc"] == b[s]["xc"] and a[s]["ctr"] == b[s]["ctr"] and a[s]["oe"] == b[s]["oe"] for s in ORDER) and res[(mode, True)][1] == res[(mode, False)][1]
        check(same, "numba = python for mode %d" % mode)
    ref = T.pair_run(tpk, geo, rws, flat)
    ok, why = R.identical(ref, res[(0, True)][0])
    check(ok, "mode 0 = t653's own kernel on the scenario tape with a trending row (%s)" % why)
    c0, g0r = res[(0, True)][0], res[(1, True)][0]
    check(c0["short"]["xc"]["gate_opens"] == 0 and int(c0["short"]["open"].max()) < 8, "control: the sell side never opens from tick 8 (the row is trending): opens %s" % c0["short"]["open"].tolist())
    sop = g0r["short"]["open"].tolist()
    check(g0r["short"]["xc"]["first_gate_open_tick"] == 8 and 8 in sop and g0r["short"]["xc"]["gate_opens"] >= 1,
          "G0: the first bypassed sell open is tick 8, the buy side holding 8 knees since tick 7 (opens %s)" % sop)
    kd = dict(zip(g0r["short"]["open"].tolist(), g0r["short"]["kind"].tolist()))
    check(all(kd[o] == 0 for o in sop if o < 8) and all(kd[o] == 3 for o in sop if o >= 8), "G0: kind 0 before the trigger, 3 (triggered and bypassed) after: %s" % kd)
    check(c0["long"]["open"].tolist() == g0r["long"]["open"].tolist() and np.array_equal(c0["long"]["profit"], g0r["long"]["profit"]), "G0: the sick (buy) side is untouched")
    i0, i1 = res[(0, True)][1], res[(1, True)][1]
    check(i0["adx_ns"]["short"] > 0 and i0["adx_flat_ns"]["short"] > 0 and i0["adx_flat_ns"]["short"] <= i0["adx_ns"]["short"] <= i0["trig_ns"]["short"],
          "control: triggered time blocked by the trending row %d h, of it with the sell side flat %d h, of triggered %d h" % (
              i0["adx_ns"]["short"] // 3600 // 10 ** 9, i0["adx_flat_ns"]["short"] // 3600 // 10 ** 9, i0["trig_ns"]["short"] // 3600 // 10 ** 9))
    check(g0r["long"]["r8"].tolist() == c0["long"]["r8"].tolist() and c0["long"]["xc"]["episodes"] == 0, "reach tick of the buy basket recorded")
    lt = res[(3, True)][0]["short"]
    lt_b = {o: p for o, p in zip(lt["open"].tolist(), lt["profit"].tolist())}
    g_b = {o: p for o, p in zip(g0r["short"]["open"].tolist(), g0r["short"]["profit"].tolist())}
    check(all(lt_b[o] > g_b[o] for o in lt_b if o >= 8 and g_b.get(o, 0) > 0.05), "GL: the bypassed baskets book more than G0's on the same opens (lots x2)")
    tt_ = res[(2, True)][0]["short"]
    cl_g = dict(zip(g0r["short"]["open"].tolist(), g0r["short"]["close"].tolist()))
    cl_t = dict(zip(tt_["open"].tolist(), tt_["close"].tolist()))
    check(tt_["xc"]["first_gate_open_tick"] == 8 and cl_t[8] > cl_g[8], "GT: the same first bypassed open, but the take is x2 so the t8 basket closes later (G0 %d, GT %d)" % (cl_g[8], cl_t[8]))
    # 4. the ledger on a hand-made pair of runs
    sick = {"open": np.array([0, 40]), "close": np.array([30, 60]), "levels": np.array([13, 9]), "kind": np.array([0, 0]), "profit": np.array([0.0, 0.0]), "oe": [90, -1, -1, 5, 0, 0]}
    healthy = {"open": np.array([5, 45, 95]), "close": np.array([6, 46, 96]), "levels": np.array([1, 1, 1]), "kind": np.array([1, 3, 1]),
               "profit": np.array([2.0, 3.0, 5.0]), "oe": [-1, -1, -1, 0, 0, 0]}
    lg = ledger({"short": healthy, "long": sick}, 8)
    check(lg["deeper"] == [1, 2.0] and lg["recovered"] == [1, 3.0] and lg["open_end"] == [1, 5.0], "ledger classes: deeper (13 knees >= 12), recovered (9 < 12), open_end: %s" % lg)
    # 5. the episode list sees the open-at-end basket
    runs_e = {"short": {"open": np.array([0]), "close": np.array([5]), "levels": np.array([9]), "r8": np.array([3]), "r12": np.array([-1]), "oe": [20, 22, -1, 8, 0, 0]},
              "long": {"open": np.array([], dtype=np.int64), "close": np.array([], dtype=np.int64), "levels": np.array([], dtype=np.int64),
                       "r8": np.array([], dtype=np.int64), "r12": np.array([], dtype=np.int64), "oe": [-1, -1, -1, 0, 0, 0]}}
    el = episode_list(runs_e, 8)
    check([(e[0], e[1], e[2]) for e in el] == [("short", 3, 5), ("short", 22, -1)] and episode_list(runs_e, 12) == [], "episodes: closed and open-at-end baskets, K=12 none")
    # 6. mini-run cache shape and the scoring helper do not need the tape
    check(set(ARMS) == {"control", "G0_8", "GT_8", "GL_8", "G0_12", "GT_12", "GL_12"}, "six fixed arms plus the control")
    print("SELF-TEST %s" % ("FAILED: %d" % len(fails) if fails else "PASSED"))
    return 1 if fails else 0


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: %s %s, G0 and GT at K=8" % MINI)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        import t629_side_burden as B
        views = B.load((MINI[0],), log=lambda *x: None) if MINI[1] == "ours" else None
        cell(MINI[0], MINI[1], views, arms=("control", "G0_8", "GT_8"), tag="_mini")
        C = load_cells((MINI[0],), (MINI[1],), tag="_mini")
        print("\n".join(mini_lines(C.get(MINI))))
        return 0
    syms = tuple(a.symbols.split(",")) if a.symbols else LIVE
    eras = tuple(a.eras.split(",")) if a.eras else ERAS
    if a.run:
        import t629_side_burden as B
        views = B.load(tuple(syms), log=lambda *x: None) if "ours" in eras else None
        for era in eras:
            for sym in syms:
                if a.skip_done and os.path.exists(os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))):
                    print("[t667] %s %s cached - skipped" % (sym, era), flush=True)
                    continue
                cell(sym, era, views, log=lambda *x: print(*x, flush=True))
        return 0
    if a.report:
        C = load_cells(syms, eras)
        Cm = load_cells((MINI[0],), (MINI[1],), tag="_mini")
        txt = render(C, mini=Cm.get(MINI), stamp=R._stamp())
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt)
            print("[t667] wrote %s" % a.write)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
