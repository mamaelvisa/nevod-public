# -*- coding: utf-8 -*-
"""T-640 stage 1: THE CLOSE RULE 'SHALLOW KNEES TO THEIR OWN TAKE' ON THE FAITHFUL ENGINE REPLICA (T-653) - zero engine.

WHY. Stage 0 (scripts/t640_own_take.py, docs/reports/T640_own_take.txt) could not judge the rule: its toy reproduced the real engine
documents on 2 of 21 leg-eras. scripts/t653_toy_fidelity.py is a tick replica that reproduces the 7 live legs x 3 eras to the cent
(FINDINGS T-653.1). This script IMPORTS it (nothing in it is edited: inputs, rows, geometry, money, the take formula and the alignment are
its own functions) and runs two HYPOTHETICAL EA close rules on it against the exact control. A lab question; nothing goes live.

THE KERNEL. t653's two-side tick machine (_pair_py) is a single numba function; a numba function cannot be subclassed, so its body is
carried here as _arm_pair_py with ONE change: the take branch (and, for 'block', a freeze of the add branch). mode 0 is the replica as
is, and that is PINNED on every cell: mode 0 must equal t653's own kernel bit for bit (open / close tick, levels, profit, hourly floating
and margin, every counter) AND the engine document (t653.exact_match, t653.gaps). If either check fails the cell is not judged.

THE RULES (K = 10, fixed; 'filled knees' = market orders of the basket, the K shallow ones = the first K of the level-sorted order array,
i.e. levels 1..K):
  control  the replica: at the take the whole basket closes (t653 S5 as built).
  carry    at a TAKE CLOSE (the crossed no-loss take, or the invalid-stops forced close of the interleaved walk) of a basket with more than
           K filled knees: the own take of the K shallow knees is computed by the replica's own formula (t653._tp over those K: lot-weighted
           average of their fills + |sum of their entry commissions| / (lots x C), + take_pips(K) at the row's current take base,
           NormalizeDouble). If the closing price is already at or past that own take, the whole basket closes (counted as 'whole at
           own'). Otherwise the knees K+1..n close at that tick's price (bid for a buy, ask for a sell; the replica's booking with
           per-deal commission and swap from each knee's own open time), pending rungs are cancelled, and the K shallow knees stay as the
           side's live basket with their own take. The ladder continues from them exactly as the replica would from a K-knee basket: the
           next market knee is level K+1, triggered when the price is step(level K+1) at the row's CURRENT step base below the fill of
           knee K (the deepest kept), with the lot of level K+1 at the current factor; gap ladders, alignment and the take re-average over
           all knees as in the replica; rows keep re-pricing the take (take_pips(n) at each landed row). When the basket again holds more
           than K knees at a take, the rule fires again (a 're-fire'). No new basket on that side while it lives (one basket per side).
  block    the same split; the K shallow knees then stay as the side's ONLY basket, FROZEN: no add, no gap ladder, no new basket on that
           side, until their own take (rows keep re-pricing it, the invalid-stops fallback does not apply - nothing is added). After
           their close the side reopens as the replica does (the same-tick reopen).
  Nothing differs from the control before the first split of a side: the first divergence is printed and checked to sit at a split.

MONEY. As t653 and the engine documents: t653.toy_leg -> t508_floor_levers.measure (liquidation income = closed + terminal floating, the
piggy floor t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp), yearly = income / years / floor. A partial
close is a closing EVENT booked at its tick; 'orders' = knees closed (the sum of levels over events), 'events' = closing events,
'baskets' = whole-basket closes. VERDICT per leg-era: t640_own_take.word (won / lost / tie with the band 0.02 x |control yearly| when
both incomes are >= 0, the income-and-floor dominance otherwise) and half_moved; scripts/verdict_table.py per cell; leg_or_law per arm
and era (effect = arm yearly - control yearly, material 0.10 as stage 0); the 7-leg portfolio (t508 _joint_leg) as reference only.

    python -X utf8 scripts/t640_replica.py --mini                          # judged mini-run: NZDCHF early, the firing counters
    python -X utf8 scripts/t640_replica.py --run --symbols AUDCAD,EURCAD   # cells into logs/t640r/ (one at a time)
    python -X utf8 scripts/t640_replica.py --report --write docs/reports/T640_replica.txt   # render the cached cells
    python -X utf8 scripts/t640_replica.py --self-test

leg:ok - every lever verdict here is per leg-era first and the per-leg word comes from scripts/leg_or_law.py; the portfolio is reference.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import math
import os
import subprocess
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

LIVE = T.LIVE
ERAS = T.ERAS
SIDES = T.SIDES
K = 10
TIE = 0.02
MATERIAL = 0.10
ARMS = ("control", "carry", "block")
MODE = {"control": 0, "carry": 1, "block": 2}
JUDGED = ("carry", "block")
MINI = ("NZDCHF", "early")
CACHE = os.path.join(ROOT, "logs", "t640r")
PRED = [("C5", 0.60, "'carry' loses the 7-leg portfolio yearly income / piggy floor on ours and wins on at most 10 of 21 leg-eras"),
        ("C6", 0.70, "the per-leg word is СВОЙСТВО ПАРЫ or НИЧЕГО for both arms on every era"),
        ("C7", 0.65, "where 'block' wins it is on income with the floor up (the frozen shallow knees ride the next leg down), not on a lower floor")]
XC = ("candidates", "whole_at_own", "splits", "refires", "rem_closed", "rem_open_end", "first_split_tick", "frozen_refused")

# the constants and the numba helpers of the replica, as module globals of this kernel (numba resolves globals at compile time)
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


# ----------------------------------------------------------------------------- the kernel
def _own_tp_py(s, Kr, op, lt, ec, buy, C, tk_pips, pipd, digits):
    """t653._tp_py over the first Kr market orders with no pending rung (the own no-loss take of the K shallow knees)."""
    sg = 1.0 if buy else -1.0
    W = 0.0
    L = 0.0
    CM = 0.0
    for j in range(Kr):
        W += lt[s, j] * op[s, j]
        L += lt[s, j]
        CM += ec[s, j]
    line = W / L + sg * CM / (L * C)
    return _rha_nb(line + sg * tk_pips * pipd, digits)


def _arm_pair_py(tn, bid, ask, rng, spr, mod, hid, H, point, digits, C2, lot02, active,
                 r_at, r_ofo, r_step, r_take, r_mi, b_step2, b_take2, b_mi2, STEP, TAKE, LOTS,
                 use_vol, use_closed, use_spread, shared, fallback, ladder, align_b, vol_pts, comm, swR, swC, swpts2, t_end, out_c, mcount, ctr, fl, mg,
                 mode, Kr, xc, lin_out, nlin):
    """t653._pair_py with the close rule. mode 0 = t653 exactly (pinned bit for bit), 1 = carry, 2 = block. out_c[s, m] = (open idx,
    close idx, levels closed, profit, gaps, kind) with kind 0 whole basket, 1 deep part of a split, 2 the kept shallow basket closed,
    5 rule candidate closed whole (the price already at the shallow knees' own take). xc[s] = the XC counters; lin_out[s, k] = seconds
    from a side's split to the close of its kept basket."""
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
    fc = np.full(2, -1, dtype=np.int64)
    b_open = np.zeros(2, dtype=np.int64)
    gap_in = np.zeros(2, dtype=np.bool_)
    gcount = np.zeros(2, dtype=np.int64)
    adx_prev = np.zeros(2, dtype=np.bool_)
    rem = np.zeros(2, dtype=np.bool_)            # the side's basket is a kept shallow basket (after a split)
    frozen = np.zeros(2, dtype=np.bool_)         # block: no add
    rem_t0 = np.zeros(2, dtype=np.int64)
    vref = np.zeros(2)                           # block: the virtual ladder of refused knees (counted, never traded)
    vlv = np.zeros(2, dtype=np.int64)
    pipd = 10.0 * point
    for i in range(N):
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
            tq = 0 if shared else s
            if last:
                if n[s] > 0:
                    fl[s, hid[i]] = C * (b * L[s] - W[s]) if buy else C * (W[s] - a * L[s])
                else:
                    fl[s, hid[i]] = 0.0
            just = False
            noreopen = False
            busy = False
            pmode = npd[s] > 0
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
                        ctr[s, 19] += 1
                if filled:
                    busy = True
                    tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TAKE[s, take[s], n[s] + npd[s]], pipd, digits)
            # 2. the take (or the forced close of the invalid-stops fallback) - THE CLOSE RULE LIVES HERE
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
                    split = False
                    cand = mode != 0 and n[s] > Kr
                    if cand:
                        xc[s, 0] += 1
                        own = _own_tp_nb(s, Kr, op, lt, ec, buy, C, TAKE[s, take[s], Kr], pipd, digits)
                        if (px >= own) if buy else (px <= own):
                            xc[s, 1] += 1
                        else:
                            split = True
                    j0 = Kr if split else 0
                    prof = 0.0
                    k1 = np.searchsorted(swR, t, side="right")
                    for j in range(j0, n[s]):
                        prof += sg * (px - op[s, j]) * C * lt[s, j]
                        prof -= ec[s, j]
                        prof -= _r2(lt[s, j] * C * px * comm)
                        k0 = np.searchsorted(swR, ot[s, j], side="right")
                        if k1 > k0:
                            prof += _r2(lt[s, j] * swpts2[s] * point * (swC[s, k1] - swC[s, k0]))
                    m = mcount[s]
                    out_c[s, m, 0] = b_open[s]
                    out_c[s, m, 1] = i
                    out_c[s, m, 2] = n[s] - j0
                    out_c[s, m, 3] = prof
                    out_c[s, m, 4] = gcount[s]
                    out_c[s, m, 5] = 1 if split else (2 if rem[s] else (5 if cand else 0))
                    mcount[s] = m + 1
                    if force:
                        ctr[s, 15] += 1
                    if split:
                        xc[s, 2] += 1
                        if rem[s]:
                            xc[s, 3] += 1
                        else:
                            rem_t0[s] = t
                        if xc[s, 6] < 0:
                            xc[s, 6] = i
                        n[s] = Kr
                        npd[s] = 0
                        latch[s] = 0
                        L[s] = 0.0
                        W[s] = 0.0
                        for j in range(Kr):
                            L[s] += lt[s, j]
                            W[s] += lt[s, j] * op[s, j]
                        tp[s] = own
                        fc[s] = -1
                        gap_in[s] = False
                        gcount[s] = 0
                        rem[s] = True
                        frozen[s] = mode == 2
                        vref[s] = op[s, Kr - 1]
                        vlv[s] = olv[s, Kr - 1]
                        just = True
                    else:
                        if rem[s]:
                            xc[s, 4] += 1
                            lin_out[s, nlin[s]] = (t - rem_t0[s]) / 1e9
                            nlin[s] += 1
                        rem[s] = False
                        frozen[s] = False
                        n[s] = 0
                        npd[s] = 0
                        L[s] = 0.0
                        W[s] = 0.0
                        fc[s] = -1
                        just = True
                        gap_in[s] = False
                        gcount[s] = 0
            # 2b. block: the frozen basket adds nothing; the knees it refuses are counted on a virtual ladder
            if frozen[s] and n[s] > 0 and not just:
                nv = vlv[s] + 1
                if nv <= NMAX:
                    dv = (vref[s] - a) if buy else (b - vref[s])
                    if dv >= (STEP[s, step[s], nv] * 10) * point:
                        xc[s, 7] += 1
                        vref[s] = a if buy else b
                        vlv[s] = nv
            # 3. an add (never on a frozen basket)
            if n[s] > 0 and not just and fc[s] < 0 and not frozen[s]:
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
                        if use_spread:
                            if t < sdead[tq]:
                                ok = False
                                ctr[s, 7] += 1
                            elif spr[i] > SPR_PTS:
                                sdead[tq] = (t // 1000000000) * 1000000000 + VOL_NS
                                ok = False
                                ctr[s, 7] += 1
                        if ok and use_vol:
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
                                if ladder and deep_pend:
                                    _align_nb(s, n, op, olv, npd, pp, plv, buy, STEP[s], step[s], point, digits)
                                    latch[s] = npd[s]
                                tp[s] = _tp_nb(s, n, op, lt, ec, npd, pp, pl, buy, C, TAKE[s, take[s], n[s] + npd[s]], pipd, digits)
                                ctr[s, 13] += 1
                                if (fallback or (ladder and pmode)) and ((b >= tp[s]) if buy else (a <= tp[s])):
                                    fc[s] = i + 2
                                    ctr[s, 16] += 1
                if ladder and align_b and not busy and npd[s] > 0 and latch[s] != npd[s] and olv[s, n[s] - 1] >= plv[s, npd[s] - 1]:
                    _align_nb(s, n, op, olv, npd, pp, plv, buy, STEP[s], step[s], point, digits)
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
                    if use_spread:
                        if t < sdead[tq]:
                            ok = False
                            ctr[s, 7] += 1
                        elif spr[i] > SPR_PTS:
                            sdead[tq] = (t // 1000000000) * 1000000000 + VOL_NS
                            ok = False
                            ctr[s, 7] += 1
                    if ok and use_vol:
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
    for s in range(2):
        if rem[s] and n[s] > 0:
            xc[s, 5] += 1
    return 0


try:
    import numba
    _own_tp_nb = numba.njit(cache=False)(_own_tp_py)
    _arm_pair_nb = numba.njit(cache=False, nogil=True)(_arm_pair_py)
except Exception:                                    # numba absent: interpreted (slow, the self-test only)
    _own_tp_nb = _own_tp_py
    _arm_pair_nb = None


def arm_run(tp: dict, geo: dict, rows: dict, flags: dict, mode: int, k: int = K, use_numba: bool = True) -> dict:
    """t653.pair_run's marshalling, the kernel above. Returns per side the t653 keys plus 'kind', 'xc' and 'linger_s'."""
    f = _arm_pair_nb if (use_numba and _arm_pair_nb is not None) else _arm_pair_py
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
    KK = max(g["TAKE"].shape[0] for g in gs)
    STEP = T._pad([g["STEP"] for g in gs], (2, S, NMAX + 2), np.int64)
    TAKE = T._pad([g["TAKE"] for g in gs], (2, KK, NMAX + 1), np.int64)
    LOTS = np.stack([g["LOTS"] for g in gs])
    swC = np.stack([g["swC"] for g in gs])
    cap = tp["N"] // 2 + 16
    out_c = np.zeros((2, cap, 6))
    mcount = np.zeros(2, dtype=np.int64)
    ctr = np.zeros((2, len(T.CTR)), dtype=np.int64)
    fl = np.zeros((2, int(tp["H"])))
    mg = np.zeros((2, int(tp["H"])))
    xc = np.zeros((2, len(XC)), dtype=np.int64)
    xc[:, 6] = -1
    lin_out = np.zeros((2, cap))
    nlin = np.zeros(2, dtype=np.int64)
    f(tp["tn"], tp["bid"], tp["ask"], tp["rng"], tp["spr"], tp["mod"], tp["hid"], int(tp["H"]), tp["point"], int(tp["digits"]),
      np.array([g["C"] for g in gs]), np.array([g["lot0"] for g in gs]), act, r_at, r_ofo,
      np.stack([r["step"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["take"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["mi"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.array([g["b_step"] for g in gs], dtype=np.int64), np.array([g["b_take"] for g in gs], dtype=np.int64),
      np.array([g["b_mi"] for g in gs], dtype=np.int64), STEP, TAKE, LOTS, bool(flags["vol"]), bool(flags["closed"]), bool(flags["vol"]),
      bool(flags.get("shared", False)), bool(flags.get("fallback", False)), bool(flags.get("ladder", False)),
      bool(flags.get("align_b", True)), int(flags.get("vol_pts", T.VOL_PTS)), float(flags.get("comm", T.COMM)), ref["swR"], swC,
      np.array([g["swpts"] for g in gs]), tp["t_end"], out_c, mcount, ctr, fl, mg, int(mode), int(k), xc, lin_out, nlin)
    out = {}
    for kk, s in enumerate(order):
        if not act[kk]:
            continue
        c = out_c[kk, :mcount[kk]]
        out[s] = {"open": c[:, 0].astype(np.int64), "close": c[:, 1].astype(np.int64), "levels": c[:, 2].astype(np.int64), "profit": c[:, 3].copy(),
                  "gaps": c[:, 4].astype(np.int64), "kind": c[:, 5].astype(np.int64), "fl": fl[kk], "mg": mg[kk],
                  "ctr": dict(zip(T.CTR, (int(x) for x in ctr[kk]))), "xc": dict(zip(XC, (int(x) for x in xc[kk]))),
                  "linger_s": lin_out[kk, :nlin[kk]].copy()}
        del c
    del out_c
    return out


def identical(ref: dict, runs: dict) -> tuple:
    """mode 0 against t653's own kernel: every array bit for bit. Returns (ok, the first difference named)."""
    for s in ref:
        a, b = ref[s], runs[s]
        for key in ("open", "close", "levels", "profit", "gaps", "fl", "mg"):
            if a[key].shape != b[key].shape or not np.array_equal(a[key], b[key]):
                return False, "%s %s" % (s, key)
        if a["ctr"] != b["ctr"]:
            return False, "%s ctr" % s
    return True, "bit-identical"


def events(tp: dict, runs: dict) -> list:
    out = []
    for s in SIDES:
        r = runs[s]
        kind = r.get("kind", np.zeros(r["close"].size, dtype=np.int64))
        for o, c, lv, p, kd in zip(r["open"], r["close"], r["levels"], r["profit"], kind):
            out.append((int(c), s, int(o), int(lv), round(float(p), 2), int(kd)))
    out.sort()
    return out


def first_divergence(tp: dict, ctl: dict, arm: dict) -> dict | None:
    e0, e1 = events(tp, ctl), events(tp, arm)
    for j in range(min(len(e0), len(e1))):
        if e0[j][:5] != e1[j][:5]:
            return {"index": j, "control": e0[j], "arm": e1[j], "at": _ts(tp["tn"][min(e0[j][0], e1[j][0])])}
    if len(e0) != len(e1):
        j = min(len(e0), len(e1))
        x = (e0 + [None])[j] or (e1 + [None])[j]
        return {"index": j, "control": (e0 + [None])[j], "arm": (e1 + [None])[j], "at": _ts(tp["tn"][x[0]])}
    return None


def _ts(ns) -> str:
    return dt.datetime.utcfromtimestamp(int(ns) / 1e9).strftime("%Y-%m-%d %H:%M:%S")


# ----------------------------------------------------------------------------- money and stats
def money_of(leg: dict, years: float) -> dict:
    import t508_floor_levers as F
    m = F.measure(leg)
    inc = m["income"] - leg.get("fl0", 0.0)
    return {"income": inc, "floor": m["floor"], "closed": m["closed"], "terminal": m["terminal"], "events": m["trades"],
            "yearly": (inc / years) / m["floor"] if m["floor"] > 0 else None}


def arm_stats(tp: dict, runs: dict) -> dict:
    kind = np.concatenate([r["kind"] for r in runs.values()])
    lv = np.concatenate([r["levels"] for r in runs.values()])
    xc = {k: sum(r["xc"][k] for r in runs.values()) for k in XC if k != "first_split_tick"}
    fs = [r["xc"]["first_split_tick"] for r in runs.values() if r["xc"]["first_split_tick"] >= 0]
    lin = np.concatenate([r["linger_s"] for r in runs.values()]) / 86400.0
    deep = int(sum(int((r["levels"][r["kind"] != 1] > K).sum()) for r in runs.values()))
    return {"orders": int(lv.sum()), "events": int(kind.size), "baskets": int(np.isin(kind, (0, 2, 5)).sum()),
            "deep_part": int((kind == 1).sum()), "kept_closed": int((kind == 2).sum()), "whole_at_own": int((kind == 5).sum()),
            "baskets_over_K": deep, "xc": xc, "first_split": _ts(tp["tn"][min(fs)]) if fs else None,
            "linger_days_med": float(np.median(lin)) if lin.size else None, "linger_days_max": float(lin.max()) if lin.size else None,
            "linger_n": int(lin.size), "opens": sum(r["ctr"]["opens"] for r in runs.values()),
            "adds": sum(r["ctr"]["adds"] for r in runs.values()), "ladders": sum(r["ctr"]["ladders"] for r in runs.values())}


# ----------------------------------------------------------------------------- one cell
def cell(sym: str, era: str, views, log=print) -> dict:
    t0 = time.time()
    src = T.sources(sym, era)
    tp = T.tape_inputs(src, log=log)
    real = T.real_row(T.real_doc(sym, era, views))
    years = (T._s(src["b"]) - T._s(src["a"])) / T.YEAR
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rowsd, geod = {}, {}
    for side in SIDES:
        rowsd[side] = T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True)
        geod[side] = T.side_geo(tp, src["cfg"], side, rowsd[side])
    C = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "years": years, "ticks": tp["N"], "cinfo": tp["cinfo"],
         "doc": src.get("doc") if isinstance(src.get("doc"), str) else None, "K": K, "arms": {},
         "real": {k: v for k, v in real.items() if k not in ("opens", "closed", "worst")}}
    ts = time.time()
    ref = T.pair_run(tp, geod, rowsd, fl2)
    log("[t640r] %s %s t653 kernel (%.0f s)" % (sym, era, time.time() - ts))
    legs, runs_all = {}, {}
    for arm in ARMS:
        ts = time.time()
        runs = arm_run(tp, geod, rowsd, fl2, MODE[arm], K)
        if arm == "control":
            ok, why = identical(ref, runs)
            ex = T.exact_match(tp, runs, real)
            mo0 = T.money(T.toy_leg(tp, runs), years)
            toy = {"income": mo0["income"], "floor": mo0["floor"], "baskets": sum(int(r["close"].size) for r in runs.values())}
            C["check"] = {"t653_identical": ok, "t653_why": why, "exact": ex, "gap": T.gaps(toy, real),
                          "doc": {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"], "orders": real["orders"]},
                          "toy": toy}
            del ref
        leg = T.toy_leg(tp, runs)
        mo = money_of(leg, years)
        st = arm_stats(tp, runs)
        C["arms"][arm] = {"money": mo, "stats": st}
        if arm != "control":
            C["arms"][arm]["divergence"] = first_divergence(tp, runs_all["control"], runs)
        legs[arm] = leg
        runs_all[arm] = runs
        log("[t640r] %s %s %-7s income %.0f floor %.0f yearly %s orders %d events %d | splits %d whole-at-own %d refires %d kept closed %d "
            "open at end %d frozen-refused %d | first split %s (%.0f s)" % (
                sym, era, arm, mo["income"], mo["floor"], _f(mo["yearly"]), st["orders"], st["events"], st["xc"]["splits"],
                st["xc"]["whole_at_own"], st["xc"]["refires"], st["xc"]["rem_closed"], st["xc"]["rem_open_end"], st["xc"]["frozen_refused"],
                st["first_split"], time.time() - ts))
    ck = C["check"]
    log("[t640r] %s %s CONTROL CHECK: t653 kernel %s; engine document income %.0f / %.0f floor %.0f / %.0f cycles %d / %d; exact baskets "
        "%d of %d (%.4f), max profit diff %.2f" % (sym, era, ck["t653_why"], ck["toy"]["income"], real["income"], ck["toy"]["floor"],
                                                   real["floor"], ck["toy"]["baskets"], real["cycles"], ck["exact"]["hit"], ck["exact"]["n"],
                                                   ck["exact"]["share"] or 0.0, ck["exact"]["dmax"]))
    for arm in JUDGED:
        C["arms"][arm]["word"] = word(C["arms"]["control"]["money"], C["arms"][arm]["money"])
        C["arms"][arm]["half"] = half_moved(C["arms"]["control"]["money"], C["arms"][arm]["money"])
    C["seconds"] = time.time() - t0
    os.makedirs(CACHE, exist_ok=True)
    with io.open(os.path.join(CACHE, "cell_%s_%s.json" % (sym, era)), "w", encoding="utf-8") as f:
        json.dump(C, f, ensure_ascii=False, indent=1, default=str)
    with gzip.open(os.path.join(CACHE, "legs_%s_%s.json.gz" % (sym, era)), "wt", encoding="utf-8") as f:
        json.dump(legs, f)
    log("[t640r] %s %s done in %.0f s" % (sym, era, C["seconds"]))
    del tp, runs_all
    return C


def word(p: dict, r: dict, tie: float = TIE) -> str:
    import t640_own_take as S0
    return S0.word(p, r, tie)


def half_moved(p: dict, r: dict) -> str:
    import t640_own_take as S0
    return S0.half_moved(p, r)


def run_cells(syms, eras, log=print) -> None:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    for sym in syms:
        for era in eras:
            cell(sym, era, views, log=log)


def load_cells(syms=LIVE, eras=ERAS) -> dict:
    out = {}
    for sym in syms:
        for era in eras:
            p = os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))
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
                if era != "all" and e != era:
                    continue
                if not c["valid"]:
                    continue
                p, a = c["arms"]["control"]["money"], c["arms"][arm]["money"]
                if p["yearly"] is None or a["yearly"] is None:
                    continue
                eff.setdefault(sym, []).append(a["yearly"] - p["yearly"])
            eff = {s: float(np.mean(v)) for s, v in eff.items()}
            out[(arm, era)] = LL.judge(eff, material=MATERIAL, name="%s %s" % (arm, era)) if len(eff) >= 3 else \
                {"verdict": "fewer than 3 legs (%d) - no word" % len(eff), "effects": eff}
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
        row = {arm: money_of(F._joint_leg([legs[k][arm] for k in ks]), years) for arm in ARMS}
        for arm in JUDGED:
            row[arm]["word"] = word(row["control"], row[arm])
            row[arm]["half"] = half_moved(row["control"], row[arm])
        row["n"] = len(ks)
        out[era] = row
    return out


def score(C: dict, J: dict, P: dict) -> list:
    out = []
    V = {k: c for k, c in C.items() if c["valid"]}
    n = len(V)
    wc = sum(1 for c in V.values() if c["arms"]["carry"]["word"] == "won")
    po = P.get("ours")
    if po is None or n < 21:
        st = "NOT SCOREABLE"
        why = "%d valid cells of 21; portfolio ours %s" % (n, "absent" if po is None else "present")
    else:
        lost = po["carry"]["word"] == "lost"
        st = "HIT" if (lost and wc <= 10) else "MISS"
        why = ("portfolio ours: control yearly %s, carry %s (%s, income %+.0f, floor %+.0f); carry won on %d of %d leg-eras" % (
            _f(po["control"]["yearly"]), _f(po["carry"]["yearly"]), po["carry"]["word"], po["carry"]["income"] - po["control"]["income"],
            po["carry"]["floor"] - po["control"]["floor"], wc, n))
    out.append(("C5", st, why))
    ws = [(k, j["verdict"]) for k, j in J.items() if k[1] in ERAS]
    bad = [(k, w) for k, w in ws if not (w == "СВОЙСТВО ПАРЫ" or w == "НИЧЕГО")]
    st6 = "NOT SCOREABLE" if not ws else ("HIT" if not bad else "MISS")
    out.append(("C6", st6, "words per arm x era: %s" % "; ".join("%s %s: %s" % (k[0], k[1], w) for k, w in ws)))
    bw = [(k, c) for k, c in V.items() if c["arms"]["block"]["word"] == "won"]
    up = [k for k, c in bw if c["arms"]["block"]["money"]["income"] > c["arms"]["control"]["money"]["income"]
          and c["arms"]["block"]["money"]["floor"] >= c["arms"]["control"]["money"]["floor"]]
    down = [k for k, c in bw if c["arms"]["block"]["money"]["floor"] < c["arms"]["control"]["money"]["floor"]]
    strict = [k for k, c in bw if c["arms"]["block"]["money"]["floor"] > c["arms"]["control"]["money"]["floor"] + 0.5]
    if not bw:
        st7 = "NOT SCOREABLE"
    elif 2 * len(up) > len(bw):
        st7 = "HIT on the half" + ("" if 2 * len(strict) > len(bw) else ", MISS on the mechanism clause")
    else:
        st7 = "MISS"
    out.append(("C7", st7, "block won on %d leg-eras: income up with the floor up or equal on %d (%s), a lower floor on %d (%s); the floor "
                "strictly UP (the parenthetical 'frozen knees ride the next leg down') on %d of %d" % (
                    len(bw), len(up), ", ".join("%s %s" % k for k in up) or "none", len(down), ", ".join("%s %s" % k for k in down) or "none",
                    len(strict), len(bw))))
    return out


# ----------------------------------------------------------------------------- rendering
def _f(x, nd=3):
    return "-" if x is None or (isinstance(x, float) and x != x) else "%.*f" % (nd, x)


def _d(x, base):
    return "%+.0f" % x + ("(%+.0f%%)" % (100.0 * x / base) if base and base > 0 else "")


def vt_rows(c: dict) -> list:
    rows = []
    d1 = c["window"][1]
    for arm in ARMS:
        a = c["arms"][arm]
        m = a["money"]
        cyc = [{"profit": m["closed"], "closed": True, "close_time": d1}, {"profit": m["terminal"], "closed": False, "open_time": ""}]
        rows.append((arm, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": a["stats"]["orders"],
                           "cycles": a["stats"]["events"]}, cyc))
    return rows


def _stamp() -> str:
    try:
        return subprocess.run(["date", "+%Y-%m-%d %H:%M"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def render(C: dict, mini=None, stamp: str = "") -> str:
    import verdict_table as VT
    import leg_or_law as LL
    for c in C.values():
        ck = c["check"]
        c["valid"] = bool(ck["t653_identical"] and ck["gap"]["income"] <= 0.001 and ck["gap"]["floor"] <= 0.001 and ck["gap"]["cycles"] <= 0.001)
    J = judge(C)
    P = portfolio(C)
    S = score(C, J, P)
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t640_replica.py --report, %s (by date); imports scripts/t653_toy_fidelity.py (not edited): sources, tape_inputs," % stamp)
    A("  build_rows, side_geo, pair_run, toy_leg, real_row, exact_match, gaps, the take formula and the alignment; the kernel _arm_pair_py is")
    A("  t653._pair_py with the take branch changed (mode 0 pinned bit for bit to t653's kernel on every cell); cells logs/t640r/cell_*.json;")
    A("  money t508_floor_levers.measure (piggy floor: t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp, liquidation")
    A("  income); words t640_own_take.word / half_moved, scripts/leg_or_law.py, scripts/verdict_table.py. K = %d, tie band %.2f, material %.2f." % (K, TIE, MATERIAL))
    A("T-640 STAGE 1: SHALLOW KNEES TO THEIR OWN TAKE ON THE FAITHFUL REPLICA - 'carry' and 'block' against the exact control, 7 legs x 3 eras")
    A("  eras: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01 (T-629 farm documents, per-side walk), ours 2022-06-01..2026-07-15")
    A("  (T215_ROBO controls, interleaved walk). Hypothetical EA close rules, a lab question: nothing goes live.")
    A("")
    A("1. THE RULES AS RUN (choices stated)")
    for line in RULES_TEXT:
        A("  " + line)
    A("")
    A("2. CONTROL REPRODUCTION (the guard that the wrapper did not change the base path): mode 0 against t653's own kernel (bit for bit) and")
    A("   against the engine document (t653.exact_match: same side, open second, close second, levels; gaps = |toy - real| / |real|)")
    A("leg     era   | t653 kernel    | doc income   floor cycles orders | control income   floor cycles | exact baskets          dmax | gaps i/f/c       | judged")
    for (sym, era), c in sorted(C.items(), key=lambda kv: (LIVE.index(kv[0][0]), ERAS.index(kv[0][1]))):
        ck = c["check"]
        A("%-7s %-5s | %-14s | %10.0f %7.0f %6d %6d | %14.0f %7.0f %6d | %5d of %5d (%.4f) %5.2f | %.3f %.3f %.3f | %s" % (
            sym, era, ck["t653_why"], ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["doc"]["orders"], ck["toy"]["income"],
            ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"], ck["exact"]["share"] or 0.0, ck["exact"]["dmax"],
            ck["gap"]["income"], ck["gap"]["floor"], ck["gap"]["cycles"], "yes" if c["valid"] else "NO"))
    nv = sum(1 for c in C.values() if c["valid"])
    A("  judged = t653 kernel bit-identical AND income, floor and cycles within 0.1 percent of the document: %d of %d cells." % (nv, len(C)))
    A("")
    if mini is not None:
        A("3. THE JUDGED MINI-RUN (%s %s, run first; the numbers are the cell's own)" % mini)
        for line in mini_lines(C.get(mini)):
            A("  " + line)
        A("")
    A("4. WHERE THE RULE FIRES (per leg-era; control 'baskets > K' = whole-basket closes with more than K knees; splits = deep parts closed;")
    A("   whole-at-own = rule candidates closed whole; refires = splits inside a kept basket (carry); kept closed / open at end; linger = days")
    A("   from a side's first split to the close of its kept basket; refused = knees the frozen block basket did not add (a virtual ladder)")
    A("leg     era   | ctl >K | carry splits whole refire kept open linger med/max  | block splits whole kept open linger med/max  refused")
    for (sym, era), c in sorted(C.items(), key=lambda kv: (LIVE.index(kv[0][0]), ERAS.index(kv[0][1]))):
        s0 = c["arms"]["control"]["stats"]
        sc, sb = c["arms"]["carry"]["stats"], c["arms"]["block"]["stats"]
        A("%-7s %-5s | %6d | %12d %5d %6d %4d %4d %7s %7s | %12d %5d %4d %4d %7s %7s %7d" % (
            sym, era, s0["baskets_over_K"], sc["xc"]["splits"], sc["xc"]["whole_at_own"], sc["xc"]["refires"], sc["xc"]["rem_closed"],
            sc["xc"]["rem_open_end"], _f(sc["linger_days_med"], 1), _f(sc["linger_days_max"], 0), sb["xc"]["splits"], sb["xc"]["whole_at_own"],
            sb["xc"]["rem_closed"], sb["xc"]["rem_open_end"], _f(sb["linger_days_med"], 1), _f(sb["linger_days_max"], 0), sb["xc"]["frozen_refused"]))
    A("")
    A("5. THE VERDICT TABLE (paired, per leg-era: arm against control on the SAME replica, tape and window; income = liquidation, floor = piggy,")
    A("   yearly = income / years / floor; trades = knees closed (orders), ev = closing events; word = t640_own_take.word, half = the half")
    A("   that moved more, relative; d = arm minus control, percent of a positive base)")
    A("leg     era   | control income   floor yearly orders    ev | carry yearly  d income      d floor   orders word  half   | block yearly  d income      d floor   orders word  half")
    for (sym, era), c in sorted(C.items(), key=lambda kv: (LIVE.index(kv[0][0]), ERAS.index(kv[0][1]))):
        p = c["arms"]["control"]
        pm = p["money"]
        seg = []
        for arm in JUDGED:
            a = c["arms"][arm]
            m = a["money"]
            seg.append("%12s %-12s %-12s %6d %-5s %-6s" % (_f(m["yearly"]), _d(m["income"] - pm["income"], pm["income"]),
                                                       _d(m["floor"] - pm["floor"], pm["floor"]), a["stats"]["orders"], a["word"], a["half"]))
        A("%-7s %-5s | %14.0f %7.0f %6s %6d %5d | %s | %s%s" % (sym, era, pm["income"], pm["floor"], _f(pm["yearly"]), p["stats"]["orders"],
                                                         p["stats"]["events"], seg[0], seg[1], "" if c["valid"] else "  (NOT JUDGED)"))
    A("")
    A("   paired count (judged cells): won / lost / tie / split")
    for arm in JUDGED:
        parts = []
        for era in ERAS + ("all",):
            ws = [c["arms"][arm]["word"] for (s, e), c in C.items() if c["valid"] and (era == "all" or e == era)]
            parts.append("%s %d/%d/%d/%d" % (era, ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split")))
        A("   %-6s %s" % (arm, "; ".join(parts)))
    A("")
    A("6. PER-LEG WORD (scripts/leg_or_law.judge on the judged cells; effect = arm yearly minus control yearly; 'all' = mean over the leg's eras)")
    rows = [j for j in J.values() if "n_legs" in j]
    if rows:
        A(LL.render(rows))
    for k, j in J.items():
        if "n_legs" not in j:
            A("  %s %s: %s" % (k[0], k[1], j["verdict"]))
    A("  effects per leg (arm yearly - control yearly):")
    for (arm, era), j in J.items():
        A("  %-6s %-5s %s" % (arm, era, "  ".join("%s %+.3f" % (s, v) for s, v in sorted(j["effects"].items()))))
    A("")
    A("7. THE 7-LEG PORTFOLIO PER ERA (t508 _joint_leg on one account; REFERENCE, not the verdict)")
    A("era   | arm     | income   floor yearly  events | d income   d floor  word  half")
    for era, row in P.items():
        for arm in ARMS:
            m = row[arm]
            ex = "" if arm == "control" else "| %+9.0f %+9.0f %-5s %s" % (m["income"] - row["control"]["income"], m["floor"] - row["control"]["floor"],
                                                                         m["word"], m["half"])
            A("%-5s | %-7s | %7.0f %7.0f %6s %7d %s" % (era, arm, m["income"], m["floor"], _f(m["yearly"]), m["events"], ex))
    A("")
    A("8. PREDICTIONS (docs/tasks.yaml T-640 predict_replica_1103, written 03.11.2026 18:40 before any number of this stage)")
    pd_ = {p[0]: p for p in PRED}
    for cid, st, why in S:
        A("  %s p=%.2f %s: %s -> %s" % (cid, pd_[cid][1], st, pd_[cid][2], why))
    A("")
    A("9. READING")
    for line in reading(C, J, P):
        A("  " + line)
    A("")
    A("10. THE ONE TABLE PER LEG-ERA (scripts/verdict_table.py; control = the replica; its words need a win under BOTH extremes of the cut)")
    A("   cost book: the replica pays what the engine document paid - fills at bid / ask of the tape, commission 0.001 percent per deal,")
    A("   spec swap per order per rollover (Thursday x3); the header line below is the helper's own (no card passed: the arms are replica runs)")
    for (sym, era), c in sorted(C.items(), key=lambda kv: (LIVE.index(kv[0][0]), ERAS.index(kv[0][1]))):
        A("")
        A("## %s %s%s" % (sym, era, "" if c["valid"] else " (NOT JUDGED: the control check failed)"))
        A(VT.render(vt_rows(c), date_to=c["window"][1], deposit=1e12, title="%s %s, %s..%s, K = %d" % (sym, era, c["window"][0], c["window"][1], K)).rstrip())
    return "\n".join(L) + "\n"


RULES_TEXT = [
    "control: t653 S5 as built - adaptive rows, ADX 30/25, vol candle and spread gates, market-closed windows, the op_stop gap ladder; on ours",
    "  the interleaved walk (shared timers, the invalid-stops fallback). The whole basket closes at its take.",
    "K = 10 FILLED knees (market orders; pending rungs are not knees). The shallow K = the first K orders of the level-sorted array (levels 1..K).",
    "The rule fires at any TAKE CLOSE of a basket with n > K: the crossed take, and also the invalid-stops forced close of the interleaved",
    "  walk (it is the EA closing at a take it could not place) - chosen, stated.",
    "Own take of the K = t653's take formula over those K alone: lot-weighted average fill + |sum of their entry commissions| / (lots x C)",
    "  + take_pips(K) at the row's CURRENT take base, NormalizeDouble at the digits; landed rows keep re-pricing it (take_pips(n) of the basket).",
    "If the closing price is already at / past that own take, the whole basket closes (no split; 'whole at own').",
    "Otherwise the knees K+1..n close at that tick's price (bid for a buy, ask for a sell), booked as the replica books (per-deal commission,",
    "  swap per order from its own open time); pending rungs are cancelled; the K stay with their own take, open times, commissions, swap.",
    "carry: the K are the side's live basket. The next market knee is level K+1 at step(level K+1, the row's current step base) below the",
    "  fill of knee K (the deepest kept), lot of level K+1 at the current factor; gap ladders, alignment and the re-averaged take as the",
    "  replica; with n > K again at a take the rule fires again (a refire). No new basket on the side while it lives.",
    "block: the K are the side's ONLY basket, frozen - no add, no gap ladder, no new basket - until their own take; then the replica's",
    "  same-tick reopen. The knees it refuses are only counted (a virtual ladder from knee K at the current step).",
    "Nothing else differs: before a side's first split every event is the control's (checked: the first divergence sits at a split).",
]


def mini_lines(c) -> list:
    if c is None:
        return ["(the mini-run cell is not in the cache)"]
    out = []
    ck = c["check"]
    out.append("control check: t653 kernel %s; engine document income %.0f / floor %.0f / cycles %d, control %.0f / %.0f / %d; exact baskets"
               " %d of %d, max profit difference %.2f" % (ck["t653_why"], ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"],
                                                          ck["toy"]["income"], ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"],
                                                          ck["exact"]["n"], ck["exact"]["dmax"]))
    s0 = c["arms"]["control"]["stats"]
    out.append("deep baskets in the control: %d whole closes with more than K = %d knees (of %d baskets)" % (s0["baskets_over_K"], K, s0["baskets"]))
    for arm in JUDGED:
        a = c["arms"][arm]
        st = a["stats"]
        dv = a.get("divergence")
        out.append("%s: rule candidates %d, splits %d, whole at own %d, refires %d, kept baskets closed %d, open at the end %d, refused knees %d;"
                   % (arm, st["xc"]["candidates"], st["xc"]["splits"], st["xc"]["whole_at_own"], st["xc"]["refires"], st["xc"]["rem_closed"],
                      st["xc"]["rem_open_end"], st["xc"]["frozen_refused"]))
        out.append("  first split %s; first divergence from the control %s: control event %s, arm event %s" % (
            st["first_split"], dv["at"] if dv else "NONE", tuple(dv["control"]) if dv and dv["control"] else "-",
            tuple(dv["arm"]) if dv and dv["arm"] else "-"))
        out.append("  (event = close tick, side, open tick, levels closed, profit, kind: 0 whole, 1 deep part, 2 kept basket, 5 whole at own)")
        fired = st["xc"]["splits"] > 0 and dv is not None and dv["arm"] is not None and dv["arm"][5] == 1 and dv["at"] == st["first_split"]
        out.append("  JUDGED: the changed path fired (%d splits) and the first divergence IS the first split: %s" % (st["xc"]["splits"], "yes" if fired else "NO"))
    return out


def reading(C: dict, J: dict, P: dict) -> list:
    out = []
    V = {k: c for k, c in C.items() if c["valid"]}
    if not V:
        return ["(no judged cell)"]
    for arm in JUDGED:
        ws = [c["arms"][arm]["word"] for c in V.values()]
        inc_up = sum(1 for c in V.values() if c["arms"][arm]["money"]["income"] > c["arms"]["control"]["money"]["income"])
        fl_up = sum(1 for c in V.values() if c["arms"][arm]["money"]["floor"] > c["arms"]["control"]["money"]["floor"])
        ordr = [c["arms"][arm]["stats"]["orders"] / c["arms"]["control"]["stats"]["orders"] for c in V.values() if c["arms"]["control"]["stats"]["orders"]]
        evr = [c["arms"][arm]["stats"]["events"] / c["arms"]["control"]["stats"]["events"] for c in V.values() if c["arms"]["control"]["stats"]["events"]]
        out.append("* %s on %d judged leg-eras: won %d, lost %d, tie %d, split %d; income higher on %d, floor higher on %d; orders arm / control "
                   "median %.3f (range %.3f..%.3f), closing events median %.3f" % (
                       arm, len(V), ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split"), inc_up, fl_up,
                       float(np.median(ordr)), min(ordr), max(ordr), float(np.median(evr))))
    for era, row in P.items():
        out.append("* portfolio %s (reference): control yearly %s, carry %s (%s), block %s (%s)" % (
            era, _f(row["control"]["yearly"]), _f(row["carry"]["yearly"]), row["carry"]["word"], _f(row["block"]["yearly"]), row["block"]["word"]))
    out += READING_EXTRA
    return out


READING_EXTRA: list = []      # the hand-written reading, filled after the numbers are seen (render reads it from logs/t640r/reading.txt)


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    point = 1e-5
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
        tn = t0 + np.arange(bid.size, dtype=np.int64) * dt_ns
        hours = tn // (3600 * 10 ** 9)
        uh, hid = np.unique(hours, return_inverse=True)
        return {"tn": tn, "bid": bid, "ask": ask, "rng": T._m1_range(tn, bid, point), "spr": np.full(bid.size, spread_pts, dtype=np.int64),
                "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid.astype(np.int64), "H": int(uh.size), "N": int(bid.size),
                "point": point, "digits": 5, "t_end": int(tn[-1]) + 1, "hour_s": uh * 3600}

    empty = T.build_rows(None, None, cfg, "long", False, False)

    def geo_for(side, c=cfg):
        g = T.geometry(c, side, {10}, {10}, {2001}, 2.0)
        g.update({"buy": side == "long", "C": 100000.0, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001,
                  "swR": np.zeros(0, dtype=np.int64), "swC": np.zeros(1), "swpts": 0.0})
        return g

    nf = dict(adaptive=0, adx=0, vol=0, closed=0)

    def one(tp_, side, flags, mode, k, nb=True):
        return arm_run(tp_, {side: geo_for(side)}, {side: empty}, flags, mode, k, use_numba=nb)[side]

    # 1. mode 0 = t653's kernel bit for bit (python and numba; plain, ladder, fallback, both sides interleaved)
    tapes = {"deep": mk([1.0, 0.9989, 0.9978, 0.9967, 0.9991, 0.9978, 0.9998, 1.00037, 1.0004]),
             "ladder": mk([1.0, 0.9910, 0.9910, 0.9934, 1.0100]),
             "walk": mk(list(1.0 + 0.004 * np.sin(np.arange(400) / 7.0) + 0.0007 * np.cos(np.arange(400) / 1.3)), dt_ns=600 * 10 ** 9)}
    for name, tpx in tapes.items():
        for flags in (nf, dict(nf, closed=1, ladder=1), dict(nf, fallback=True, shared=True)):
            for nb in (True, False):
                geo = {"long": geo_for("long"), "short": geo_for("short")}
                rows = {"long": empty, "short": empty}
                ref = T.pair_run(tpx, geo, rows, flags, use_numba=nb)
                got = arm_run(tpx, geo, rows, flags, 0, 2, use_numba=nb)
                ok, why = identical(ref, got)
                check(ok, "mode 0 = t653 kernel on tape '%s' flags %s numba=%s (%s)" % (name, sorted(k for k, v in flags.items() if v), nb, why))
    # 2. carry on the deep tape, K = 2: knees at ask 1.0001 / 0.9990 / 0.9979 / 0.9968 (lots .01 .02 .03 .03), joint take 0.99903 crossed
    # at bid 0.9991 (tick 4); own take of the 2 = (0.010001 + 0.019980) / 0.03 + 0.03 / 3000 + 0.0010 = 1.000377 -> 1.00038
    own = T._rha((0.01 * 1.0001 + 0.02 * 0.9990) / 0.03 + 0.03 / 3000.0 + 0.0010, 5)
    check(abs(own - 1.00038) < 1e-12, "own take of the 2 shallow knees 1.00038 (%.5f)" % own)
    tpd = tapes["deep"]
    deep_p = (0.9991 - 0.9979) * 1e5 * 0.03 + (0.9991 - 0.9968) * 1e5 * 0.03 - 0.03 - 0.03 - 2 * round(0.03 * 1e5 * 0.9991 * 1e-5, 2)
    kept_p = (1.0004 - 1.0001) * 1e5 * 0.01 + (1.0004 - 0.9990) * 1e5 * 0.02 - 0.01 - 0.02 - round(0.01 * 1.0004, 2) - round(0.02 * 1.0004, 2)
    refire_p = (0.9998 - 0.9979) * 1e5 * 0.03 - 0.03 - round(0.03 * 0.9998, 2)
    for nb in (True, False):
        rc = one(tpd, "long", nf, 1, 2, nb)
        ev = list(zip(rc["close"].tolist(), rc["levels"].tolist(), rc["kind"].tolist()))
        check(ev == [(4, 2, 1), (6, 1, 1), (8, 2, 2)], "carry: deep 2 knees close at tick 4, knee 3 re-added at tick 5 (step of level 3 below knee 2) "
              "and closed as a refire at tick 6, the 2 shallow knees close at their own take at tick 8, not at 1.00037 (numba=%s, %s)" % (nb, ev))
        check(np.allclose(rc["profit"], [deep_p, refire_p, kept_p], atol=1e-9), "carry: booked profits %.2f / %.2f / %.2f (%s)" % (
            deep_p, refire_p, kept_p, np.round(rc["profit"], 4).tolist()))
        check(rc["xc"]["splits"] == 2 and rc["xc"]["refires"] == 1 and rc["xc"]["rem_closed"] == 1 and rc["xc"]["first_split_tick"] == 4
              and rc["ctr"]["adds"] == 4 and rc["ctr"]["opens"] == 2, "carry counters: 2 splits, 1 refire, 1 kept close, first split tick 4, 4 adds, the reopen at tick 8")
        check(abs(rc["linger_s"][0] - 4 * 3600.0) < 1e-6, "carry: the kept basket lingered 4 hours (tick 4 -> 8)")
        # the floating of the kept basket at tick 5's hour (before tick 5's add): C x (bid x L - W) over the 2 shallow knees
        check(abs(rc["fl"][5] - 1e5 * (0.9978 * 0.03 - (0.01 * 1.0001 + 0.02 * 0.9990))) < 1e-6 and abs(rc["mg"][4] - 1e5 * (0.01 * 1.0001 + 0.02 * 0.9990) / 500.0) < 1e-6,
              "carry: floating and margin after the split are the 2 kept knees only")
        rb = one(tpd, "long", nf, 2, 2, nb)
        ev = list(zip(rb["close"].tolist(), rb["levels"].tolist(), rb["kind"].tolist()))
        check(ev == [(4, 2, 1), (8, 2, 2)] and rb["ctr"]["adds"] == 3 and rb["ctr"]["opens"] == 2 and rb["xc"]["frozen_refused"] == 1,
              "block: the split at tick 4, NO add at tick 5 (one refused knee counted), nothing at 0.9998 / 1.00037, the own take at tick 8 and the "
              "same-tick reopen (numba=%s, %s)" % (nb, ev))
        check(np.allclose(rb["profit"], [deep_p, kept_p], atol=1e-9), "block: booked profits %.2f / %.2f" % (deep_p, kept_p))
    # 3. the whole basket closes when the price is already at the own take; with n <= K nothing changes
    tpw = mk([1.0, 0.9989, 0.9978, 0.9967, 1.0010])
    r0 = one(tpw, "long", nf, 0, 2)
    for mode in (1, 2):
        r1 = one(tpw, "long", nf, mode, 2)
        check(r1["close"].tolist() == r0["close"].tolist() and np.array_equal(r1["profit"], r0["profit"]) and r1["kind"].tolist() == [5]
              and r1["xc"]["whole_at_own"] == 1 and r1["xc"]["splits"] == 0, "mode %d: a jump past the own take closes the whole basket as the control" % mode)
    r10 = one(tpd, "long", nf, 1, 10)
    rr0 = one(tpd, "long", nf, 0, 10)
    check(np.array_equal(r10["profit"], rr0["profit"]) and r10["xc"]["candidates"] == 0, "K = 10 on a 4-knee basket: the rule never fires, = control")
    # 4. the sell mirror: knees at bid 1.0 / 1.0011 / 1.0022 / 1.0033, the joint take crossed on the ask, the 2 kept knees with their own take
    tps = mk([1.0, 1.0011, 1.0022, 1.0033, 1.0008, 0.9990])
    rs = one(tps, "short", nf, 2, 2)
    own_s = T._rha((0.01 * 1.0 + 0.02 * 1.0011) / 0.03 - 0.03 / 3000.0 - 0.0010, 5)
    check(rs["levels"].tolist() == [2, 2] and rs["kind"].tolist() == [1, 2] and rs["close"].tolist() == [4, 5] and 1.0008 + 0.0001 > own_s >= 0.9991,
          "sell block: deep 2 close on the ask at tick 4, the 2 shallow at their own take %.5f on tick 5 (%s)" % (own_s, rs["close"].tolist()))
    # 5. first divergence = the first split
    tpg = {"tn": tpd["tn"]}
    ctl = {"long": one(tpd, "long", nf, 0, 2), "short": {"open": np.zeros(0, dtype=np.int64), "close": np.zeros(0, dtype=np.int64),
                                                         "levels": np.zeros(0, dtype=np.int64), "profit": np.zeros(0), "kind": np.zeros(0, dtype=np.int64)}}
    arm = {"long": one(tpd, "long", nf, 1, 2), "short": ctl["short"]}
    dv = first_divergence(tpg, ctl, arm)
    check(dv is not None and dv["index"] == 0 and dv["arm"][5] == 1 and dv["at"] == _ts(tpd["tn"][4]), "first divergence at the first split (tick 4)")
    # 6. money and words
    leg = {"hours": [(0, 0.0, 1.0), (3600, -50.0, 1.0), (7200, 10.0, 1.0)], "cycles": [(3600, 5.0)], "fl0": 0.0, "carried": False}
    mo = money_of(leg, 1.0)
    check(abs(mo["income"] - 15.0) < 1e-9 and mo["floor"] > 0 and mo["events"] == 1, "money: liquidation income = closed + terminal; a piggy floor")
    p = {"income": 100.0, "floor": 100.0, "yearly": 1.0}
    check(word(p, {"income": 101.0, "floor": 100.0, "yearly": 1.01}) == "tie" and word(p, {"income": 110.0, "floor": 100.0, "yearly": 1.1}) == "won"
          and word(p, {"income": 90.0, "floor": 100.0, "yearly": 0.9}) == "lost", "words: tie band 0.02 x the control yearly")
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: %s %s" % MINI)
    ap.add_argument("--run", action="store_true", help="run the cells (--symbols, --eras) into logs/t640r/")
    ap.add_argument("--report", action="store_true", help="render the cached cells")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        run_cells((MINI[0],), (MINI[1],))
        C = load_cells((MINI[0],), (MINI[1],))
        print("\n".join(mini_lines(C.get(MINI))))
        return 0
    syms = tuple(a.symbols.split(",")) if a.symbols else LIVE
    eras = tuple(a.eras.split(",")) if a.eras else ERAS
    if a.run:
        run_cells(syms, eras)
        return 0
    if a.report:
        C = load_cells(syms, eras)
        rp = os.path.join(CACHE, "reading.txt")
        if os.path.exists(rp):
            with io.open(rp, encoding="utf-8") as f:
                READING_EXTRA[:] = [x.rstrip("\n") for x in f if x.strip()]
        txt = render(C, mini=MINI if MINI in C else None, stamp=_stamp())
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt)
            print("[t640r] wrote %s" % a.write)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
