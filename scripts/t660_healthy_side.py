# -*- coding: utf-8 -*-
"""T-660: THE HEALTHY SIDE REACTS TO THE SINKING SIDE (lot, take, step x2 while the other side holds 8+ knees) on the T-653 replica.

WHY (docs/tasks.yaml T-660, the operator's word 04.11.2026 21:32). The piggy floor is set at the hour the sinking side floats deepest; in
that stretch the price trends and the healthy side closes fast, so extra income from it lands exactly when the floor is being set; the
opposite risk - on a reversal the enlarged healthy side becomes the next hang. Four FIXED arms, no search (the ranking rule is not
engaged). A hypothetical EA feature, a lab question: nothing goes live.

THE MACHINE. scripts/t653_toy_fidelity.py is IMPORTED and not edited (inputs, rows, geometry, money, take formula, alignment are its
own). Its two-side tick kernel (_pair_py) is one numba function; its body is carried here as _hs_pair_py, as scripts/t640_replica.py
does, with ONE change: the coupling rule below. mode 0 is the replica as is and is PINNED on every cell: mode 0 must equal t653's own
kernel bit for bit (open / close tick, levels, profit, hourly floating and margin, every counter; t640_replica.identical) AND the engine
document within 0.1 percent on income, floor and cycles (t653.exact_match, t653.gaps). A cell failing either is not judged.

THE RULE (K = 8, fixed; chosen BEFORE any number: NEW BASKETS ONLY, the clean EA-like rule).
  trigger   side h is triggered while the OPPOSITE side holds K or more FILLED knees (market orders of its live basket, filled op_stop
            rungs included, unfilled pending rungs not counted); released when the opposite basket closes (its knee count resets) -
            a live basket's filled-knee count never falls otherwise, so 'drops below 8' happens only at its close.
  read      at the instant side h OPENS a new basket (its first order), in the kernel's tick order (side 0 = SELL then side 1 = BUY on
            every tick: a SELL open sees the BUY count as of the previous tick, a BUY open sees the SELL count after this tick's SELL
            actions). A basket opened while triggered is BOOSTED and keeps the boost until its own close, whatever the opposite side
            does meanwhile; a basket already open when the trigger starts is NOT changed; release changes only which later baskets
            are boosted. A boosted basket's own depth can trigger the other side in turn (both directions are symmetric).
  L         a boosted basket's first-knee lot is the base lot x2 and its ladder compounds from it as the engine does: lot(n) =
            round_half_away(min(2 x base x M(n), max_lot x 2 x base), 0.01) at the row's CURRENT factor (the cap is a coefficient of
            the base lot, so it doubles too); pending op_stop rungs take the same doubled tier lots.
  T         a boosted basket's take: the row's take BASE x2, tier corrections unchanged (take_pips(n) at base 2 x take; level-3 fixed
            take unchanged), applied at the open and RE-PRICED as the rows re-price (each landed row re-prices the boosted basket's
            take at 2 x its new take base) - exactly how the engine scales the base and not the add-ons.
  S         a boosted basket's step: the row's step BASE x2, tier add-ons unchanged (step(n) at base 2 x step), for every knee, gap
            rung and alignment of that basket, following the row's current step base. No range clamp on the doubled values.
  LT        L and T together.
  control   mode 0: the trigger is still COUNTED (time share, episodes, opens that would be boosted), nothing is changed.

MONEY AND VERDICT (scripts/t640_replica.py's code, imported): t653.toy_leg -> t640_replica.money_of = t508_floor_levers.measure
(liquidation income = closed + terminal floating; piggy floor = t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine
mode tp); yearly = income / years / floor; trades = orders closed (sum of levels), baskets = closed baskets. Word per leg-era =
t640_own_take.word (tie band 0.02 x |control yearly| when both incomes >= 0, income-and-floor dominance otherwise) and half_moved;
scripts/verdict_table.py per cell; scripts/leg_or_law.py per arm and era (effect = arm yearly - control yearly, material 0.10); the
7-leg one-account portfolio (t508 _joint_leg) per arm and era.

    python -X utf8 scripts/t660_healthy_side.py --mini                          # judged mini-run: NZDCHF early
    python -X utf8 scripts/t660_healthy_side.py --run --symbols AUDCAD,EURCAD   # cells into logs/t660/ (one at a time)
    python -X utf8 scripts/t660_healthy_side.py --report --write docs/reports/T660_healthy_side.txt
    python -X utf8 scripts/t660_healthy_side.py --self-test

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
import t640_replica as R             # noqa: E402  the wrapper whose control check, money and verdict code are reused

LIVE = T.LIVE
ERAS = T.ERAS
SIDES = T.SIDES
KT = 8
TIE = R.TIE
MATERIAL = R.MATERIAL
ARMS = ("control", "L", "T", "S", "LT")
MODE = {"control": 0, "L": 1, "T": 2, "S": 3, "LT": 4}
JUDGED = ("L", "T", "S", "LT")
MINI = ("NZDCHF", "early")
CACHE = os.path.join(ROOT, "logs", "t660")
XC = ("episodes", "boosted_opens", "boosted_closed", "first_boost_tick", "opens_while_trig", "boosted_open_end", "first_trig_open_tick")
PRED = [("H1", 0.55, "(L) lowers the 7-leg one-account portfolio floor on at least 2 of 3 eras, while per leg it is a coin (no ЗАКОН)"),
        ("H2", 0.60, "(T) loses on at least 11 of 21 leg-eras (fewer closes, the healthy side becomes the next hang on a reversal)"),
        ("H3", 0.60, "(S) ties the control on at least 12 of 21 leg-eras (the healthy side is shallow, the step rarely binds)"),
        ("H4", 0.70, "the per-leg word is СВОЙСТВО ПАРЫ or НИЧЕГО for every arm on every era"),
        ("H5", 0.55, "the trigger is active less than 20 percent of the time on most legs")]
_f = R._f
_d = R._d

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


# ----------------------------------------------------------------------------- the kernel (t653._pair_py + the coupling rule, marked T-660)
def _hs_pair_py(tn, bid, ask, rng, spr, mod, hid, H, point, digits, C2, lot02, active,
             r_at, r_ofo, r_step, r_take, r_mi, b_step2, b_take2, b_mi2, STEP, TAKE, LOTS,
             use_vol, use_closed, use_spread, shared, fallback, ladder, align_b, vol_pts, comm, swR, swC, swpts2, t_end, out_c, mcount, ctr, fl, mg,
                STEPX, TAKEX, LOTSX, lot0x, mode, Kt, xc, tt):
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
    useL = mode == 1 or mode == 4
    useT = mode == 2 or mode == 4
    useS = mode == 3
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
                    out_c[s, m, 5] = 1.0 if bst[s] else 0.0            # T-660: 1 = a boosted basket
                    if bst[s]:
                        xc[s, 2] += 1
                    bst[s] = False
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
                        # T-660: the trigger is read at the open - the OPPOSITE side holds Kt or more filled knees (market orders,
                        # pending rungs not counted) at this instant of the tick loop; the basket keeps the boost to its close
                        if active[1 - s] and n[1 - s] >= Kt:
                            xc[s, 4] += 1
                            if xc[s, 6] < 0:
                                xc[s, 6] = i
                            if mode != 0:
                                bst[s] = True
                                xc[s, 1] += 1
                                if xc[s, 3] < 0:
                                    xc[s, 3] = i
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
            if last:
                mg[s, hid[i]] = C * W[s] / LEVERAGE
        # T-660: the trigger clock after both sides acted on this tick; side h is triggered while the opposite side holds Kt+ knees
        dur = tn[i + 1] - t if i + 1 < N else 0
        anyc = False
        for h in range(2):
            cnd = active[h] and active[1 - h] and n[1 - h] >= Kt
            if cnd:
                tt[h] += dur
                anyc = True
                if not tprev[h]:
                    xc[h, 0] += 1
            tprev[h] = cnd
        if anyc:
            tt[2] += dur
    for s in range(2):
        if bst[s] and n[s] > 0:
            xc[s, 5] += 1
    return 0


def _sc_pair_py(tn, bid, ask, rng, spr, mod, hid, H, point, digits, C2, lot02, active,
             r_at, r_ofo, r_step, r_take, r_mi, b_step2, b_take2, b_mi2, STEP, TAKE, LOTS,
             use_vol, use_closed, use_spread, shared, fallback, ladder, align_b, vol_pts, comm, swR, swC, swpts2, t_end, out_c, mcount, ctr, fl, mg,
                SSTEP, STAKE, SLOTS, slot0, thr, nst, xs, dep):
    """T-660 SCHEDULE KERNEL (t653._pair_py + the staged coupling rule, marked T-660). Both sides over the tape, side 0 = SELL processed before side 1 = BUY on every tick (the interleaved order; with shared=False and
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
    stg = np.full(2, -1, dtype=np.int64)         # T-660: the stage of the side's live basket (-1 = plain)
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
                        TKr = STAKE[stg[s], s] if stg[s] >= 0 else TAKE[s]      # T-660: a boosted basket re-prices with its stage's take table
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
            TKs = STAKE[stg[s], s] if stg[s] >= 0 else TAKE[s]      # T-660: the boosted basket's stage tables (new baskets only)
            STs = SSTEP[stg[s], s] if stg[s] >= 0 else STEP[s]
            LTs = SLOTS[stg[s], s] if stg[s] >= 0 else LOTS[s]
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
                    out_c[s, m, 5] = stg[s] + 1.0                      # T-660: 0 = plain, k = boosted at stage k
                    if stg[s] >= 0:
                        xs[s, 3 + stg[s]] += 1
                    stg[s] = -1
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
                        # T-660: the stage is read at the open - the deepest threshold reached by the OPPOSITE side's filled knees
                        # (market orders, pending rungs not counted) at this instant; the basket keeps its stage to its close
                        dpt = n[1 - s] if active[1 - s] else 0
                        kk = -1
                        for j in range(nst):
                            if dpt >= thr[j]:
                                kk = j
                        stg[s] = kk
                        if kk >= 0:
                            xs[s, kk] += 1
                            if xs[s, 6] < 0:
                                xs[s, 6] = i
                        TKs = STAKE[kk, s] if kk >= 0 else TAKE[s]
                        lo = slot0[kk, s] if kk >= 0 else lot02[s]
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
            if last:
                mg[s, hid[i]] = C * W[s] / LEVERAGE
        # T-660: the depth clock after both sides acted on this tick: time of healthy side h at the opposite side's filled-knee count
        dur = tn[i + 1] - t if i + 1 < N else 0
        for h in range(2):
            if active[h] and active[1 - h]:
                dep[h, n[1 - h]] += dur
    for s in range(2):
        if stg[s] >= 0 and n[s] > 0:
            xs[s, 7] += 1
    return 0


try:
    import numba
    _hs_pair_nb = numba.njit(cache=False, nogil=True)(_hs_pair_py)
    _sc_pair_nb = numba.njit(cache=False, nogil=True)(_sc_pair_py)
except Exception:                                    # numba absent: interpreted (slow, the self-test only)
    _hs_pair_nb = None
    _sc_pair_nb = None


# ----------------------------------------------------------------------------- the doubled tables
def lot_ladder_x(cfg: dict, side: str, mult: float, k: float = 2.0) -> list:
    """t653.lot_ladder with the base lot x k: lots of knees 1..15 = round_half_away(min(M(n), cap) x k x base, 0.01) - the cap is a
    coefficient of the base lot (FINDINGS lot-cap), so it scales with it; the ladder compounds from the doubled first knee."""
    import t599_pool_lot_shape as LS
    sd = T.SD[side]
    lf = LS.lot_fields(cfg, sd)
    base = float(lf["lots_base"]) * k
    cap = float(lf["max_lot_base"] or 0.0)
    M = LS.multipliers(lf, NMAX, multi_lots_factor_base=mult)
    out = [T._rha(base, 2)]
    for x in M[1:]:
        y = min(x, cap) if cap > 0 else x
        out.append(T._rha(base * y, 2))
    return out


def add_x(g: dict, cfg: dict, side: str, steps, takes, mis, base_mult: float) -> dict:
    """The boosted tables at the SAME indices as the replica's: STEPX[v, lvl] = step(lvl) at base 2v, TAKEX[v, n] = take_pips(n) at base
    2v (tier add-ons, corrections and the level-3 fixed take unchanged), LOTSX[mi] = the doubled-base ladder; lot0x = the doubled first lot."""
    import t594_tiers as TI
    sd = T.SD[side]
    STEPX = np.zeros_like(g["STEP"])
    for s in set(steps):
        for lv in range(1, NMAX + 2):
            STEPX[s, lv] = TI.step_at_level(cfg, sd, lv, base_step=2 * s)
    TAKEX = np.zeros_like(g["TAKE"])
    for k in set(takes):
        for c in range(1, NMAX + 1):
            TAKEX[k, c] = TI.take_at_count(cfg, sd, c, base_take=2 * k)
    LOTSX = np.zeros((2002, NMAX))
    for mi in set(mis):
        LOTSX[mi] = lot_ladder_x(cfg, side, base_mult if mi == 2001 else 1.0 + mi / 1000.0)
    return dict(g, STEPX=STEPX, TAKEX=TAKEX, LOTSX=LOTSX, lot0x=T._rha(2.0 * float(cfg["lots_base_" + sd]), 2))


def side_geo_x(tp: dict, cfg: dict, side: str, rows: dict) -> dict:
    """t653.side_geo (its own value sets, copied) plus the boosted tables."""
    sd = T.SD[side]
    g = T.side_geo(tp, cfg, side, rows)
    b_step, b_take = int(cfg["grid_step_base_pips_" + sd]), int(cfg["take_proffit_base_pips_" + sd])
    steps = set(int(x) for x in rows["step"][rows["ofo"] == 1]) | {b_step}
    steps = {s for s in steps if 5 <= s <= 2000} | {b_step}
    takes = set(int(x) for x in rows["take"][rows["ofo"] == 1]) | {b_take}
    mis = set(int(x) for x in rows["mi"][rows["ofo"] == 1]) | {2001}
    return add_x(g, cfg, side, steps, takes, mis, float(cfg["multi_lots_factor_base_" + sd]))


# ----------------------------------------------------------------------------- the run
def hs_run(tp: dict, geo: dict, rows: dict, flags: dict, mode: int, kt: int = KT, use_numba: bool = True) -> tuple:
    """t653.pair_run's marshalling for the kernel above. Returns (runs, info): runs per side = the t653 keys plus 'kind' (1 = boosted
    basket) and 'xc' (the XC counters); info = trigger nanoseconds per healthy side and of the union, the tape span."""
    f = _hs_pair_nb if (use_numba and _hs_pair_nb is not None) else _hs_pair_py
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
    STEPX = T._pad([g["STEPX"] for g in gs], (2, S, NMAX + 2), np.int64)
    TAKEX = T._pad([g["TAKEX"] for g in gs], (2, KK, NMAX + 1), np.int64)
    LOTS = np.stack([g["LOTS"] for g in gs])
    LOTSX = np.stack([g["LOTSX"] for g in gs])
    swC = np.stack([g["swC"] for g in gs])
    cap = min(tp["N"] // 2 + 16, 4000000)            # baskets per side; the 21 cells close at most ~15 000 per side
    out_c = np.zeros((2, cap, 6))
    mcount = np.zeros(2, dtype=np.int64)
    ctr = np.zeros((2, len(T.CTR)), dtype=np.int64)
    fl = np.zeros((2, int(tp["H"])))
    mg = np.zeros((2, int(tp["H"])))
    xc = np.zeros((2, len(XC)), dtype=np.int64)
    xc[:, 3] = -1
    xc[:, 6] = -1
    tt = np.zeros(3, dtype=np.int64)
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
      STEPX, TAKEX, LOTSX, np.array([g["lot0x"] for g in gs]), int(mode), int(kt), xc, tt)
    if int(mcount.max()) >= cap:
        raise RuntimeError("basket buffer full (%d)" % cap)
    out = {}
    for kk, s in enumerate(order):
        if not act[kk]:
            continue
        c = out_c[kk, :mcount[kk]]
        out[s] = {"open": c[:, 0].astype(np.int64), "close": c[:, 1].astype(np.int64), "levels": c[:, 2].astype(np.int64), "profit": c[:, 3].copy(),
                  "gaps": c[:, 4].astype(np.int64), "kind": c[:, 5].astype(np.int64), "fl": fl[kk], "mg": mg[kk],
                  "ctr": dict(zip(T.CTR, (int(x) for x in ctr[kk]))), "xc": dict(zip(XC, (int(x) for x in xc[kk])))}
        del c
    del out_c
    span = int(tp["tn"][-1] - tp["tn"][0]) if tp["N"] > 1 else 0
    info = {"trig_ns": {"short": int(tt[0]), "long": int(tt[1])}, "union_ns": int(tt[2]), "span_ns": span}
    return out, info


# ----------------------------------------------------------------------------- statistics and the proof of the mini-run
def trig_stats(tp: dict, runs: dict, info: dict) -> dict:
    """The trigger per healthy side h (h triggered = the OTHER side holds KT+ filled knees) and the boosted baskets."""
    span = max(info["span_ns"], 1)
    out = {"share": {s: info["trig_ns"][s] / span for s in SIDES}, "union_share": info["union_ns"] / span,
           "trig_hours": {s: info["trig_ns"][s] / 3.6e12 for s in SIDES}, "episodes": {}, "opens_while_trig": {}, "boosted_opens": {},
           "boosted_closed": {}, "boosted_open_end": {}}
    for s in SIDES:
        x = runs[s]["xc"]
        out["episodes"][s] = x["episodes"]
        out["opens_while_trig"][s] = x["opens_while_trig"]
        out["boosted_opens"][s] = x["boosted_opens"]
        out["boosted_closed"][s] = x["boosted_closed"]
        out["boosted_open_end"][s] = x["boosted_open_end"]
    ft = [runs[s]["xc"]["first_trig_open_tick"] for s in SIDES if runs[s]["xc"]["first_trig_open_tick"] >= 0]
    fb = [runs[s]["xc"]["first_boost_tick"] for s in SIDES if runs[s]["xc"]["first_boost_tick"] >= 0]
    out["first_trig_open_tick"] = int(min(ft)) if ft else None
    out["first_boost_tick"] = int(min(fb)) if fb else None
    out["first_trig_open"] = R._ts(tp["tn"][min(ft)]) if ft else None
    out["first_boost"] = R._ts(tp["tn"][min(fb)]) if fb else None
    kind = np.concatenate([runs[s]["kind"] for s in SIDES])
    lv = np.concatenate([runs[s]["levels"] for s in SIDES])
    pr = np.concatenate([runs[s]["profit"] for s in SIDES])
    days = np.concatenate([(tp["tn"][runs[s]["close"]] - tp["tn"][runs[s]["open"]]) / 86400e9 for s in SIDES])
    b = kind == 1
    out["boosted"] = {"n": int(b.sum()), "levels_mean": float(lv[b].mean()) if b.any() else None, "deep": int((lv[b] >= KT).sum()),
                      "profit": float(pr[b].sum()), "days_med": float(np.median(days[b])) if b.any() else None,
                      "days_max": float(days[b].max()) if b.any() else None}
    out["plain"] = {"n": int((~b).sum()), "levels_mean": float(lv[~b].mean()) if (~b).any() else None, "deep": int((lv[~b] >= KT).sum()),
                    "profit": float(pr[~b].sum())}
    return out


def first_hour_diff(ctl: dict, arm: dict):
    """The first tape hour at which the hourly floating or margin of either side differs between two runs (None = never)."""
    best = None
    for s in SIDES:
        for key in ("fl", "mg"):
            d = np.nonzero(ctl[s][key] != arm[s][key])[0]
            if d.size and (best is None or d[0] < best):
                best = int(d[0])
    return best


def proof(tp: dict, ctl: dict, cst: dict, arm: dict, ast: dict) -> dict:
    """The arm's first difference from the control must not come before its first boosted open, and that open must be the control's
    first open-while-triggered (the paths are identical until then). An arm with no boosted open must equal the control."""
    dv = R.first_divergence(tp, ctl, arm)
    fh = first_hour_diff(ctl, arm)
    fb = ast["first_boost_tick"]
    if fb is None:
        same, why = R.identical(ctl, arm)
        return {"ok": bool(same and dv is None and fh is None), "why": "no boosted open; arm = control: %s" % why, "divergence": dv,
                "first_hour_diff": None, "first_boost": None}
    hb = int(tp["hid"][fb])
    ok_open = fb == cst["first_trig_open_tick"]
    ok_ev = dv is None or min(x[0] for x in (dv["control"], dv["arm"]) if x) >= fb
    ok_h = fh is None or fh >= hb
    return {"ok": bool(ok_open and ok_ev and ok_h), "first_boost": R._ts(tp["tn"][fb]), "first_boost_hour": R._ts(int(tp["hour_s"][hb]) * 10 ** 9),
            "control_first_trig_open": cst["first_trig_open"], "same_tick": bool(ok_open), "divergence": dv,
            "first_hour_diff": R._ts(int(tp["hour_s"][fh]) * 10 ** 9) if fh is not None else None, "hour_lag": (fh - hb) if fh is not None else None,
            "why": "first boosted open = control's first open-while-triggered: %s; first differing closing event not before it: %s; first differing "
                   "hour (floating / margin) not before its hour: %s" % (ok_open, ok_ev, ok_h)}


def run_stats(runs: dict) -> dict:
    return {"orders": int(sum(int(r["levels"].sum()) for r in runs.values())), "baskets": int(sum(int(r["close"].size) for r in runs.values())),
            "opens": int(sum(r["ctr"]["opens"] for r in runs.values())), "adds": int(sum(r["ctr"]["adds"] for r in runs.values())),
            "deep": int(sum(int((r["levels"] >= KT).sum()) for r in runs.values()))}


# ----------------------------------------------------------------------------- THE SCHEDULE SEARCH (scope_1104, the operator's word 04.11 about 21:40)
GRID = {"lot": (1.0, 1.5, 2.0, 3.0), "mult": (0.8, 1.0, 1.25, 1.5), "take": (0.5, 0.75, 1.0, 1.5, 2.0), "step": (0.75, 1.0, 1.5, 2.0)}
KNOBS = ("lot", "mult", "take", "step")
THRESH = (6, 8, 10, 12, 14)
N_CAND = 48
SEED = 660
HALF_SEED = 6600
NO_THR = 10 ** 6
FIXED = {"L": [{"thr": KT, "lot": 2.0, "mult": 1.0, "take": 1.0, "step": 1.0}],
         "T": [{"thr": KT, "lot": 1.0, "mult": 1.0, "take": 2.0, "step": 1.0}],
         "S": [{"thr": KT, "lot": 1.0, "mult": 1.0, "take": 1.0, "step": 2.0}],
         "LT": [{"thr": KT, "lot": 2.0, "mult": 1.0, "take": 2.0, "step": 1.0}]}
SCHED_RULE = [
    "CANDIDATES (stated before any number; python random.Random(%d), drawn in this order, nothing hand-picked): %d schedules; for each:" % (SEED, N_CAND),
    "  s = choice((1, 2, 3)); thresholds = sorted(sample((6, 8, 10, 12, 14), s)); per stage, in the order lot, mult, take, step:",
    "  lot = choice((1, 1.5, 2, 3)), mult = choice((0.8, 1, 1.25, 1.5)), take = choice((0.5, 0.75, 1, 1.5, 2)), step = choice((0.75, 1, 1.5, 2));",
    "  a stage with all four = 1 is dropped and redrawn. The 4 fixed arms (L, T, S, LT at K = 8) are reported apart.",
    "STAGE RULE: at a healthy side's NEW basket open, the stage = the deepest threshold reached by the opposite side's CURRENT filled-knee count",
    "  (as the base arms: market orders incl. filled rungs, read at the open in tick order SELL then BUY); the basket keeps that stage's factors",
    "  to its own close (new baskets only; release as in the base arms). Below the first threshold the basket is plain.",
    "FACTORS of a stage: first-knee lot = round_half_away(lot x base lot, 0.01); knee lot multiplier = the row's CURRENT factor x mult, rounded",
    "  to 0.001 and held inside the engine's accepted range [1.0, 3.0] (mult = 1 leaves the factor untouched); the ladder compounds from both:",
    "  lot(n) = round_half_away(min(M(n), cap) x lot x base, 0.01) with M at the multiplied factor; take = take_pips(n) at base",
    "  round_half_away(take x row take base), min 1 (corrections unchanged), re-priced at every landed row; step = step(n) at base",
    "  round_half_away(step x row step base), min 1 (tier add-ons unchanged). The 4 fixed arms are 1-stage schedules (threshold 8).",
    "FAMILIES (a structural rule, not a list): per candidate the score of a knob = the sum over its stages of log(factor) / the largest",
    "  |log(factor)| of that knob's grid (lot log 3, mult log 1.5, take log 2, step log 2 - so each knob spans -1..+1 per stage); the dominant knob",
    "  is the largest |score| (ties: lot, mult, take, step in that order) and its sign names the family (lot_up, mult_up, mult_down, take_up,",
    "  take_down, step_up, step_down); deep_only = the first threshold >= 12 (an overlay family); all = the 48.",
    "RANKING (CLAUDE.md): the metric = candidate yearly minus control yearly on the SAME leg-era (the era level cancels); scripts/rank_signal.py",
    "  signal(selection, judging) per leg, early -> mid and mid -> early; a leg permits ranking only when BOTH directions allow it; ours is",
    "  in-sample, reference only. Random-half control: one half of the 48 drawn by random.Random(%d).sample(range(48), 24), the same for" % HALF_SEED,
    "  every leg and direction, against the top half ranked on the selection half; both medians on the judging half.",
]


def candidates(n: int = N_CAND, seed: int = SEED) -> list:
    """The stated random rule (SCHED_RULE). Returns [{'id', 'stages': [{'thr', 'lot', 'mult', 'take', 'step'}, ...]}]."""
    import random
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        s = rng.choice((1, 2, 3))
        th = sorted(rng.sample(THRESH, s))
        stages = []
        for k in range(s):
            while True:
                st = {}
                for q in KNOBS:
                    st[q] = float(rng.choice(GRID[q]))
                if any(st[q] != 1.0 for q in KNOBS):
                    break
            st["thr"] = th[k]
            stages.append(st)
        out.append({"id": "C%02d" % len(out), "stages": stages})
    return out


def family(c: dict) -> str:
    import math
    sc = {q: sum(math.log(st[q]) for st in c["stages"]) / max(abs(math.log(x)) for x in GRID[q]) for q in KNOBS}
    q = max(KNOBS, key=lambda x: (abs(sc[x]), -KNOBS.index(x)))
    return q + ("_up" if sc[q] > 0 else "_down")


def families(cands: list) -> dict:
    out = {"all": [c["id"] for c in cands]}
    for c in cands:
        out.setdefault(family(c), []).append(c["id"])
    out["deep_only"] = [c["id"] for c in cands if c["stages"][0]["thr"] >= 12]
    return out


def _ri(x: float) -> int:
    return max(1, int(np.floor(x + 0.5)))


def sched_tables(cfg: dict, side: str, g: dict, steps, takes, mis, base_mult: float, st: dict, cache: dict) -> tuple:
    """(STEPX, TAKEX, LOTSX, lot0x) of one stage at the replica's own indices; cached per (side, knob, factor)."""
    import t594_tiers as TI
    sd = T.SD[side]
    key = (side, "step", st["step"])
    if key not in cache:
        X = np.zeros_like(g["STEP"])
        for v in set(steps):
            b = _ri(st["step"] * v)
            for lv in range(1, NMAX + 2):
                X[v, lv] = TI.step_at_level(cfg, sd, lv, base_step=b)
        cache[key] = X
    key2 = (side, "take", st["take"])
    if key2 not in cache:
        X = np.zeros_like(g["TAKE"])
        for v in set(takes):
            b = _ri(st["take"] * v)
            for c in range(1, NMAX + 1):
                X[v, c] = TI.take_at_count(cfg, sd, c, base_take=b)
        cache[key2] = X
    key3 = (side, "lots", st["lot"], st["mult"])
    if key3 not in cache:
        X = np.zeros((2002, NMAX))
        for mi in set(mis):
            m = base_mult if mi == 2001 else 1.0 + mi / 1000.0
            if st["mult"] != 1.0:
                m = min(3.0, max(1.0, round(m * st["mult"], 3)))
            X[mi] = lot_ladder_x(cfg, side, m, k=st["lot"])
        cache[key3] = X
    return cache[key], cache[key2], cache[key3], T._rha(st["lot"] * float(cfg["lots_base_" + sd]), 2)


def geo_sets(cfg: dict, side: str, rows: dict) -> tuple:
    """The value sets t653.side_geo builds its tables over (copied)."""
    sd = T.SD[side]
    b_step, b_take = int(cfg["grid_step_base_pips_" + sd]), int(cfg["take_proffit_base_pips_" + sd])
    steps = set(int(x) for x in rows["step"][rows["ofo"] == 1]) | {b_step}
    steps = {s for s in steps if 5 <= s <= 2000} | {b_step}
    takes = set(int(x) for x in rows["take"][rows["ofo"] == 1]) | {b_take}
    mis = set(int(x) for x in rows["mi"][rows["ofo"] == 1]) | {2001}
    return steps, takes, mis, float(cfg["multi_lots_factor_base_" + sd])


def sc_run(tp: dict, geo: dict, rows: dict, flags: dict, stages: list, cfg: dict, cache: dict, use_numba: bool = True) -> tuple:
    """The schedule kernel. stages = [] is the control. Returns (runs, info): runs per side = the t653 keys plus 'kind' (0 plain,
    k = stage k) and 'xs' (boosted opens per stage, closed per stage, first boost tick, open at the end); info['dep'] = ns of each healthy
    side at each opposite filled-knee count."""
    f = _sc_pair_nb if (use_numba and _sc_pair_nb is not None) else _sc_pair_py
    order = ("short", "long")
    gs = [geo.get(s) for s in order]
    act = np.array([g is not None for g in gs], dtype=np.bool_)
    ref = next(g for g in gs if g is not None)
    gs = [g if g is not None else ref for g in gs]
    rs = [rows.get(s) or rows.get("long") or rows.get("short") for s in order]
    r_at, r_ofo = rs[0]["at"], rs[0]["ofo"]
    S = max(g["STEP"].shape[0] for g in gs)
    KK = max(g["TAKE"].shape[0] for g in gs)
    STEP = T._pad([g["STEP"] for g in gs], (2, S, NMAX + 2), np.int64)
    TAKE = T._pad([g["TAKE"] for g in gs], (2, KK, NMAX + 1), np.int64)
    LOTS = np.stack([g["LOTS"] for g in gs])
    SSTEP = np.zeros((3, 2, S, NMAX + 2), dtype=np.int64)
    STAKE = np.zeros((3, 2, KK, NMAX + 1), dtype=np.int64)
    SLOTS = np.zeros((3, 2, 2002, NMAX))
    slot0 = np.zeros((3, 2))
    thr = np.full(3, NO_THR, dtype=np.int64)
    for k, st in enumerate(stages):
        thr[k] = int(st["thr"])
        for j, side in enumerate(order):
            if not act[j]:
                continue
            sx, tx, lx, l0 = sched_tables(cfg, side, gs[j], *gs[j]["sets"], st, cache)
            SSTEP[k, j][tuple(slice(0, d) for d in sx.shape)] = sx
            STAKE[k, j][tuple(slice(0, d) for d in tx.shape)] = tx
            SLOTS[k, j] = lx
            slot0[k, j] = l0
    swC = np.stack([g["swC"] for g in gs])
    cap = min(tp["N"] // 2 + 16, 4000000)
    out_c = np.zeros((2, cap, 6))
    mcount = np.zeros(2, dtype=np.int64)
    ctr = np.zeros((2, len(T.CTR)), dtype=np.int64)
    fl = np.zeros((2, int(tp["H"])))
    mg = np.zeros((2, int(tp["H"])))
    xs = np.zeros((2, 8), dtype=np.int64)
    xs[:, 6] = -1
    dep = np.zeros((2, NMAX + 2), dtype=np.int64)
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
      SSTEP, STAKE, SLOTS, slot0, thr, int(len(stages)), xs, dep)
    if int(mcount.max()) >= cap:
        raise RuntimeError("basket buffer full (%d)" % cap)
    out = {}
    for kk, s in enumerate(order):
        if not act[kk]:
            continue
        c = out_c[kk, :mcount[kk]]
        out[s] = {"open": c[:, 0].astype(np.int64), "close": c[:, 1].astype(np.int64), "levels": c[:, 2].astype(np.int64), "profit": c[:, 3].copy(),
                  "gaps": c[:, 4].astype(np.int64), "kind": c[:, 5].astype(np.int64), "fl": fl[kk], "mg": mg[kk],
                  "ctr": dict(zip(T.CTR, (int(x) for x in ctr[kk]))), "xs": [int(x) for x in xs[kk]]}
        del c
    del out_c
    span = int(tp["tn"][-1] - tp["tn"][0]) if tp["N"] > 1 else 0
    return out, {"dep": {s: [int(x) for x in dep[k]] for k, s in enumerate(order)}, "span_ns": span}


def same_runs(a: dict, b: dict) -> tuple:
    """Two runs of the two kernels: every array, counter and the kind column bit for bit."""
    ok, why = R.identical(a, b)
    if not ok:
        return ok, why
    for s in a:
        if not np.array_equal(a[s]["kind"], b[s]["kind"]):
            return False, "%s kind" % s
    return True, "bit-identical"


def depth_share(info: dict, th: int) -> float:
    """Side-time share (sum over the two healthy sides) at an opposite filled-knee count >= th."""
    span = max(info["span_ns"], 1)
    return sum(sum(info["dep"][s][th:]) for s in SIDES) / span


def stage_share(info: dict, stages: list) -> list:
    span = max(info["span_ns"], 1)
    out = []
    for k, st in enumerate(stages):
        a = int(st["thr"])
        b = int(stages[k + 1]["thr"]) if k + 1 < len(stages) else NMAX + 2
        out.append(sum(sum(info["dep"][s][a:b]) for s in SIDES) / span)
    return out


def cand_row(tp: dict, runs: dict, info: dict, stages: list, years: float) -> tuple:
    leg = T.toy_leg(tp, runs)
    mo = R.money_of(leg, years)
    xs = [sum(runs[s]["xs"][j] for s in SIDES) for j in range(8)]
    kind = np.concatenate([runs[s]["kind"] for s in SIDES])
    lv = np.concatenate([runs[s]["levels"] for s in SIDES])
    pr = np.concatenate([runs[s]["profit"] for s in SIDES])
    row = {"money": {k: mo[k] for k in ("income", "floor", "yearly", "closed", "terminal")}, "stats": run_stats(runs),
           "stage_opens": xs[0:3], "stage_closed": xs[3:6], "open_end": xs[7], "stage_share": stage_share(info, stages),
           "boosted_deep": int(((kind > 0) & (lv >= KT)).sum()), "boosted_profit": float(pr[kind > 0].sum()),
           "first_boost": R._ts(tp["tn"][min(x for x in (runs[s]["xs"][6] for s in SIDES) if x >= 0)]) if any(runs[s]["xs"][6] >= 0 for s in SIDES) else None}
    return row, leg


def leg_arrays(leg: dict) -> dict:
    h = np.array(leg["hours"], dtype=np.float64).reshape(-1, 3)
    c = np.array(leg["cycles"], dtype=np.float64).reshape(-1, 2)
    return {"ep": h[:, 0].astype(np.int64), "fl": h[:, 1], "mg": h[:, 2], "ct": c[:, 0].astype(np.int64), "cp": c[:, 1]}


def save_cand_legs(sym: str, era: str, legs: dict, tag: str = "") -> None:
    ep = None
    z = {}
    for name, leg in legs.items():
        a = leg_arrays(leg)
        if ep is None:
            ep = a["ep"]
            z["ep"] = ep
        elif not np.array_equal(ep, a["ep"]):
            raise ValueError("hour axes differ")
        z["fl_" + name], z["mg_" + name], z["ct_" + name], z["cp_" + name] = a["fl"], a["mg"], a["ct"], a["cp"]
    np.savez_compressed(os.path.join(CACHE, "cands%s_%s_%s.npz" % (tag, sym, era)), **z)


def load_cand_leg(z, name: str) -> dict:
    ep = z["ep"]
    return {"hours": list(zip(ep.tolist(), z["fl_" + name].tolist(), z["mg_" + name].tolist())),
            "cycles": list(zip(z["ct_" + name].tolist(), z["cp_" + name].tolist())), "fl0": 0.0, "carried": False}


def cut(c: dict, k: int) -> dict:
    return {"id": c["id"] + "_cut%d" % k, "stages": c["stages"][:k]}


KEEP = {}      # the combined run hands the base kernel's fixed-arm runs of cell() to sched_cell() (no second run of the same arm)


def load_inputs(sym: str, era: str, views, log=print) -> tuple:
    src = T.sources(sym, era)
    return src, T.tape_inputs(src, log=log), T.real_row(T.real_doc(sym, era, views))


def sched_cell(sym: str, era: str, views, cands: list, log=print, tag: str = "", pre=None) -> dict:
    """One leg-era of the schedule search: the control (schedule kernel, no stage) pinned to t653 and the engine document, the 4 fixed arms
    by BOTH kernels (bit for bit), the candidates."""
    t0 = time.time()
    src, tp, real = pre if pre is not None else load_inputs(sym, era, views, log)
    years = (T._s(src["b"]) - T._s(src["a"])) / T.YEAR
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rowsd, geod = {}, {}
    for side in SIDES:
        rowsd[side] = T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True)
        geod[side] = side_geo_x(tp, src["cfg"], side, rowsd[side])
        geod[side]["sets"] = geo_sets(src["cfg"], side, rowsd[side])
    cache = {}
    S = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "years": years, "ticks": tp["N"], "cands": {}, "fixed": {}}
    ts = time.time()
    ref = T.pair_run(tp, geod, rowsd, fl2)
    ctl, info = sc_run(tp, geod, rowsd, fl2, [], src["cfg"], cache)
    ok, why = R.identical(ref, ctl)
    del ref
    ex = T.exact_match(tp, ctl, real)
    mo0 = T.money(T.toy_leg(tp, ctl), years)
    toy = {"income": mo0["income"], "floor": mo0["floor"], "baskets": sum(int(r["close"].size) for r in ctl.values())}
    g = T.gaps(toy, real)
    S["check"] = {"t653_identical": ok, "t653_why": why, "exact": ex, "gap": g, "toy": toy}
    S["valid"] = bool(ok and g["income"] <= 0.001 and g["floor"] <= 0.001 and g["cycles"] <= 0.001)
    S["depth_share"] = {str(th): depth_share(info, th) for th in THRESH}
    crow, cleg = cand_row(tp, ctl, info, [], years)
    S["control"] = crow
    legs = {"control": cleg}
    log("[t660s] %s %s control: t653 %s, document gaps %.4f/%.4f/%.4f -> %s; depth share >= 6/8/10/12/14: %s (%.0f s)" % (
        sym, era, why, g["income"], g["floor"], g["cycles"], "judged" if S["valid"] else "NOT JUDGED",
        " ".join("%.4f" % S["depth_share"][str(th)] for th in THRESH), time.time() - ts))
    for arm in JUDGED:
        ts = time.time()
        kept = KEEP.pop((sym, era, arm), None) if KEEP is not None else None
        a = kept if kept is not None else hs_run(tp, geod, rowsd, fl2, MODE[arm], KT)[0]
        b, _ = sc_run(tp, geod, rowsd, fl2, FIXED[arm], src["cfg"], cache)
        ok2, why2 = same_runs(a, b)
        S["fixed"][arm] = {"identical": ok2, "why": why2}
        log("[t660s] %s %s fixed arm %s as a 1-stage schedule: %s (%.0f s)" % (sym, era, arm, why2, time.time() - ts))
        del a, b
    for c in cands:
        ts = time.time()
        runs, inf = sc_run(tp, geod, rowsd, fl2, c["stages"], src["cfg"], cache)
        row, leg = cand_row(tp, runs, inf, c["stages"], years)
        row["word"] = R.word(crow["money"], row["money"])
        row["half"] = R.half_moved(crow["money"], row["money"])
        S["cands"][c["id"]] = row
        legs[c["id"]] = leg
        log("[t660s] %s %s %-9s yearly %s (control %s) income %.0f floor %.0f orders %d | stage opens %s share %s | %s (%.0f s)" % (
            sym, era, c["id"], _f(row["money"]["yearly"]), _f(crow["money"]["yearly"]), row["money"]["income"], row["money"]["floor"],
            row["stats"]["orders"], row["stage_opens"][:len(c["stages"])], " ".join("%.4f" % x for x in row["stage_share"]), row["word"],
            time.time() - ts))
        del runs
    S["seconds"] = time.time() - t0
    os.makedirs(CACHE, exist_ok=True)
    with io.open(os.path.join(CACHE, "sched%s_%s_%s.json" % (tag, sym, era)), "w", encoding="utf-8") as f:
        json.dump(S, f, ensure_ascii=False, indent=1, default=str)
    save_cand_legs(sym, era, legs, tag)
    log("[t660s] %s %s schedule cell done in %.0f s" % (sym, era, S["seconds"]))
    del tp
    return S


def load_sched(syms=LIVE, eras=ERAS, tag: str = "") -> dict:
    out = {}
    for sym in syms:
        for era in eras:
            p = os.path.join(CACHE, "sched%s_%s_%s.json" % (tag, sym, era))
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(sym, era)] = json.load(f)
    return out


def _yr(m: dict):
    return m["yearly"] if m["yearly"] is not None else None


def deltas(S: dict, ids: list) -> dict:
    """{(sym, era): {id: candidate yearly - control yearly}} on judged cells."""
    out = {}
    for k, c in S.items():
        if not c["valid"]:
            continue
        cy = _yr(c["control"]["money"])
        out[k] = {i: (c["cands"][i]["money"]["yearly"] - cy) for i in ids if i in c["cands"] and c["cands"][i]["money"]["yearly"] is not None and cy is not None}
    return out


def ranking(S: dict, cands: list) -> dict:
    """Per leg, both directions: rank_signal on the SAME 48 candidates (metric = yearly minus control yearly), the top-half and the
    random-half medians on the judging half, the best-on-selection's judging result (named only where both directions allow)."""
    import random
    import rank_signal as RS
    ids = [c["id"] for c in cands]
    D = deltas(S, ids)
    half = set(random.Random(HALF_SEED).sample(range(len(ids)), len(ids) // 2))
    rnd = [ids[j] for j in sorted(half)]
    out = {}
    for sym in LIVE:
        if (sym, "early") not in D or (sym, "mid") not in D:
            continue
        e, m = D[(sym, "early")], D[(sym, "mid")]
        com = [i for i in ids if i in e and i in m]
        row = {"n": len(com)}
        for name, sel, jud in (("early->mid", e, m), ("mid->early", m, e)):
            sig = RS.signal([sel[i] for i in com], [jud[i] for i in com], "%s %s" % (sym, name))
            order = sorted(com, key=lambda i: -sel[i])          # rank:ok - the pre-check rank_signal.signal above judges this very ranking
            top = order[:len(com) // 2]
            r_ = [i for i in rnd if i in com]
            best = order[0]
            row[name] = {"signal": sig, "top_med": float(np.median([jud[i] for i in top])), "rnd_med": float(np.median([jud[i] for i in r_])),
                         "all_med": float(np.median([jud[i] for i in com])), "best": best, "best_sel": sel[best], "best_jud": jud[best]}
        row["allowed"] = bool(row["early->mid"]["signal"]["allowed"] and row["mid->early"]["signal"]["allowed"])
        if ("%s" % sym, "ours") in D:
            o = D[(sym, "ours")]
            row["ours_ref"] = RS.signal([m[i] for i in com if i in o], [o[i] for i in com if i in o], "%s mid->ours (in-sample)" % sym)
        out[sym] = row
    return out


def fam_median_money(c: dict, ids: list) -> dict:
    xs = [c["cands"][i] for i in ids if i in c["cands"]]
    mo = {"income": float(np.median([x["money"]["income"] for x in xs])), "floor": float(np.median([x["money"]["floor"] for x in xs]))}
    ys = [x["money"]["yearly"] for x in xs if x["money"]["yearly"] is not None]
    mo["yearly"] = float(np.median(ys)) if ys else None
    mo["orders"] = float(np.median([x["stats"]["orders"] for x in xs]))
    mo["baskets"] = float(np.median([x["stats"]["baskets"] for x in xs]))
    return mo


def fam_judge(S: dict, fams: dict) -> dict:
    """Per family and era: leg_or_law word on the per-leg effect (median over the family of candidate yearly - control yearly) and the
    paired count of the family-median money against the control (won / lost / tie / split)."""
    import leg_or_law as LL
    out = {}
    for fam, ids in fams.items():
        if not ids:
            continue
        for era in ERAS:
            eff, ws = {}, []
            for (sym, e), c in S.items():
                if e != era or not c["valid"]:
                    continue
                cy = c["control"]["money"]["yearly"]
                d = [c["cands"][i]["money"]["yearly"] - cy for i in ids if i in c["cands"] and c["cands"][i]["money"]["yearly"] is not None and cy is not None]
                if d:
                    eff[sym] = float(np.median(d))
                fm = fam_median_money(c, ids)
                ws.append(R.word(c["control"]["money"], fm))
            j = LL.judge(eff, material=MATERIAL, name="%s %s" % (fam, era)) if len(eff) >= 3 else {"verdict": "fewer than 3 legs", "effects": eff}
            j["paired"] = {w: ws.count(w) for w in ("won", "lost", "tie", "split")}
            j["n_cands"] = len(ids)
            out[(fam, era)] = j
    return out


def top_leg(S: dict, cands: list, era: str):
    """The leg with the largest |median over all candidates of (candidate yearly - control yearly)| on that era (leg_or_law's top leg of
    the family 'all') - a rule, recomputed from the numbers, not a name."""
    ids = [c["id"] for c in cands]
    eff = {}
    for (sym, e), c in S.items():
        if e != era or not c["valid"]:
            continue
        cy = c["control"]["money"]["yearly"]
        d = [c["cands"][i]["money"]["yearly"] - cy for i in ids if i in c["cands"] and c["cands"][i]["money"]["yearly"] is not None and cy is not None]
        if d:
            eff[sym] = abs(float(np.median(d)))
    return max(eff, key=eff.get) if eff else None


def cand_portfolios(S: dict, cands: list, tag: str = "", drop_top: bool = False) -> dict:
    """Per era and candidate: the 7-leg one-account portfolio (t508 _joint_leg of the legs' curves), cached in logs/t660/; drop_top = the
    same without the era's top leg (top_leg)."""
    import t508_floor_levers as F
    p = os.path.join(CACHE, "cand_portfolios%s%s.json" % (tag, "_droptop" if drop_top else ""))
    have = {}
    if os.path.exists(p):
        with io.open(p, encoding="utf-8") as f:
            have = json.load(f)
    ids = ["control"] + [c["id"] for c in cands]
    for era in ERAS:
        ks = [k for k in S if k[1] == era and S[k]["valid"]]
        if drop_top:
            tl = top_leg(S, cands, era)
            ks = [k for k in ks if k[0] != tl]
        sig = ",".join(sorted(k[0] for k in ks))
        if len(ks) < 2 or (have.get(era, {}).get("_legs") == sig and all(i in have[era] for i in ids)):
            continue
        zs = {k: np.load(os.path.join(CACHE, "cands%s_%s_%s.npz" % (tag, k[0], k[1]))) for k in ks}
        years = S[ks[0]]["years"]
        row = {"_legs": sig}
        for i in ids:
            m = R.money_of(F._joint_leg([load_cand_leg(zs[k], i) for k in ks]), years)
            row[i] = {"income": m["income"], "floor": m["floor"], "yearly": m["yearly"],
                      "orders": sum((S[k]["control"] if i == "control" else S[k]["cands"][i])["stats"]["orders"] for k in ks)}
        have[era] = row
        with io.open(p, "w", encoding="utf-8") as f:
            json.dump(have, f)
    return have


def score_z(S: dict, cands: list, RK: dict, FJ: dict, CP: dict, fams: dict) -> list:
    out = []
    nl = len(RK)
    forb = [s for s, r in RK.items() if not r["allowed"]]
    out.append(("Z1", "NOT SCOREABLE" if nl < 7 else ("HIT" if len(forb) >= 5 else "MISS"),
                "ranking forbidden (either direction) on %d of %d legs: %s" % (len(forb), nl, ", ".join(
                    "%s (e->m rho %s ratio %s; m->e rho %s ratio %s)" % (s, RK[s]["early->mid"]["signal"].get("rho"), RK[s]["early->mid"]["signal"].get("ratio"),
                                                                         RK[s]["mid->early"]["signal"].get("rho"), RK[s]["mid->early"]["signal"].get("ratio")) for s in RK))))
    ids = [c["id"] for c in cands]
    ws = {}
    for era in ("early", "mid"):
        if era not in CP:
            continue
        r = CP[era]
        ys = [r[i]["yearly"] for i in ids if r[i]["yearly"] is not None]
        fm = {"income": float(np.median([r[i]["income"] for i in ids])), "floor": float(np.median([r[i]["floor"] for i in ids])),
              "yearly": float(np.median(ys)) if ys else None}
        ws[era] = (R.word(r["control"], fm), fm, r["control"])
    out.append(("Z2", "NOT SCOREABLE" if len(ws) < 2 else ("HIT" if all(w[0] in ("lost", "tie") for w in ws.values()) else "MISS"),
                "family median of all 48 on the 7-leg portfolio: %s" % "; ".join("%s %s (median yearly %s vs control %s)" % (
                    e, w[0], _f(w[1]["yearly"]), _f(w[2]["yearly"])) for e, w in ws.items())))
    fid = sorted(set(fams.get("lot_up", []) + fams.get("mult_up", [])))
    hit = n = nboth = 0
    det = []
    for k, c in sorted(S.items(), key=_key):
        if not c["valid"] or not fid:
            continue
        fm = fam_median_money(c, fid)
        cm = c["control"]["money"]
        w = R.word(cm, fm)
        n += 1
        if fm["income"] > cm["income"] and fm["floor"] > cm["floor"] and w == "tie":
            hit += 1
        both = fm["income"] > cm["income"] and fm["floor"] > cm["floor"]
        nboth += 1 if both else 0
        det.append("%s %s %s" % (k[0], k[1][:1], "I+F+%s" % w if both else w))
    out.append(("Z3", "NOT SCOREABLE" if n < 21 else ("HIT" if 2 * hit > n else "MISS"),
                "lot_up + mult_up family (%d candidates) median: income AND floor up together on %d of %d leg-eras, and with the yearly inside the "
                "tie band on %d (I+F = both up; %s)" % (len(fid), nboth, n, hit, ", ".join(det))))
    better = sum(1 for r in RK.values() for d in ("early->mid", "mid->early") if r[d]["top_med"] > r[d]["rnd_med"])
    tot = 2 * len(RK)
    out.append(("Z4", "NOT SCOREABLE" if tot < 14 else ("HIT" if better <= tot // 2 else "MISS"),
                "the top-half median beat the random-half median on the judging half in %d of %d (leg x direction)" % (better, tot)))
    law = [f for f in fams if all(FJ.get((f, e), {}).get("verdict", "").startswith("ЗАКОН") for e in ("early", "mid"))]
    out.append(("Z5", "NOT SCOREABLE" if not FJ else ("HIT" if not law else "MISS"),
                "families with a ЗАКОН word on both early and mid: %s" % (", ".join(law) or "none")))
    return out


def sched_lines(S: dict, cands: list, stamp: str = "", tag: str = "") -> list:
    import verdict_table as VT
    import leg_or_law as LL
    import rank_signal as RS
    fams = families(cands)
    L = []
    A = L.append
    A("")
    A("=" * 150)
    A("PART B. THE SCHEDULE SEARCH (docs/tasks.yaml T-660 scope_1104 and predict_search_1104, the operator's word 04.11 about 21:40)")
    A("")
    A("B1. THE RULE AND THE CANDIDATES (generated by the code below before any run; the list is the generator's output, seed %d)" % SEED)
    for line in SCHED_RULE:
        A("  " + line)
    for c in cands:
        A("  %s  %-9s %s" % (c["id"], family(c), " | ".join("knee>=%d: lot %.2g mult %.3g take %.3g step %.3g" % (
            st["thr"], st["lot"], st["mult"], st["take"], st["step"]) for st in c["stages"])))
    A("  family sizes: %s" % ", ".join("%s %d" % (f, len(v)) for f, v in fams.items()))
    A("")
    A("B2. CONTROL AND IDENTITY PER CELL (control = the schedule kernel with no stage, against t653's own kernel and the engine document;")
    A("    the 4 fixed arms run by the base kernel and as 1-stage schedules must be bit for bit equal; depth share = side-time share at an")
    A("    opposite filled-knee count >= 6 / 8 / 10 / 12 / 14 in the control)")
    A("leg     era   | t653 kernel    | gaps i/f/c        | fixed arms L T S LT    | depth share >= 6      8     10     12     14 | judged")
    for (sym, era), c in sorted(S.items(), key=_key):
        ck = c["check"]
        A("%-7s %-5s | %-14s | %.3f %.3f %.3f | %-22s | %13.4f %6.4f %6.4f %6.4f %6.4f | %s" % (
            sym, era, ck["t653_why"][:14], ck["gap"]["income"], ck["gap"]["floor"], ck["gap"]["cycles"],
            " ".join(("=" if c["fixed"].get(a, {}).get("identical") else "DIFF") for a in JUDGED),
            *[c["depth_share"][str(th)] for th in THRESH], "yes" if c["valid"] else "NO"))
    A("")
    A("B3. DO THE DEEP STAGES FIRE (per leg-era: candidates whose stage 2 / stage 3 boosted at least one basket, of those that have it;")
    A("    median side-time share of stage 1 / 2 / 3 over the candidates that have the stage)")
    A("leg     era   | st2 fired  st3 fired | share st1   st2     st3")
    for (sym, era), c in sorted(S.items(), key=_key):
        f2 = [c["cands"][x["id"]]["stage_opens"][1] > 0 for x in cands if len(x["stages"]) >= 2 and x["id"] in c["cands"]]
        f3 = [c["cands"][x["id"]]["stage_opens"][2] > 0 for x in cands if len(x["stages"]) >= 3 and x["id"] in c["cands"]]
        sh = [[c["cands"][x["id"]]["stage_share"][k] for x in cands if len(x["stages"]) > k and x["id"] in c["cands"]] for k in range(3)]
        A("%-7s %-5s | %4d of %-3d %4d of %-3d | %8s %7s %7s" % (sym, era, sum(f2), len(f2), sum(f3), len(f3),
                                                              *[_f(float(np.median(v)), 4) if v else "-" for v in sh]))
    A("")
    RK = ranking(S, cands)
    A("B4. THE RANKING PRE-CHECK PER LEG (scripts/rank_signal.py on the SAME %d candidates; metric = candidate yearly - control yearly;" % len(cands))
    A("    allowed only when rho > %.1f AND drift/spread < %.1f in BOTH directions; top = median on the judging half of the top half ranked on" % (RS.RHO_MIN, RS.RATIO_MAX))
    A("    the selection half; rnd = the seeded random half's median there; all = the median of all; ours is in-sample, reference only)")
    A("leg     direction  |    rho  spread   drift  ratio  allowed | top med  rnd med  all med | best on selection (sel -> judging)")
    for sym, r in RK.items():
        for d in ("early->mid", "mid->early"):
            x = r[d]
            sg = x["signal"]
            A("%-7s %-10s | %+6.3f %7.4f %7.4f %6s %-7s | %+7.4f %+8.4f %+8.4f | %s" % (
                sym, d, sg.get("rho", 0.0), sg.get("spread", 0.0), sg.get("drift", 0.0), sg.get("ratio"), "yes" if sg.get("allowed") else "NO",
                x["top_med"], x["rnd_med"], x["all_med"],
                ("%s %+.4f -> %+.4f" % (x["best"], x["best_sel"], x["best_jud"])) if r["allowed"] else "(not named: the pre-check forbids ranking on this leg)"))
        if "ours_ref" in r:
            A("%-7s %-10s | %+6.3f (reference, in-sample) %s" % (sym, "mid->ours", r["ours_ref"].get("rho", 0.0), r["ours_ref"]["verdict"]))
    al = [s for s, r in RK.items() if r["allowed"]]
    A("  ranking permitted (both directions) on %d of %d legs%s" % (len(al), len(RK), (": " + ", ".join(al)) if al else ""))
    A("")
    FJ = fam_judge(S, fams)
    A("B5. FAMILIES: per-leg word (scripts/leg_or_law.py; effect per leg = median over the family of candidate yearly - control yearly) and")
    A("    the paired count of the family-median money against the control per leg-era (won / lost / tie / split)")
    rows = [j for j in FJ.values() if "n_legs" in j]
    if rows:
        A(LL.render(rows))
    A("family     era   | n  | paired w/l/t/s | effects per leg")
    for (fam, era), j in FJ.items():
        p = j["paired"]
        A("%-10s %-5s | %2d | %2d/%2d/%2d/%2d    | %s" % (fam, era, j["n_cands"], p["won"], p["lost"], p["tie"], p["split"],
                                                        "  ".join("%s %+.3f" % (s, v) for s, v in sorted(j["effects"].items()))))
    A("")
    CP = cand_portfolios(S, cands, tag)
    A("B6. THE 7-LEG ONE-ACCOUNT PORTFOLIO (each candidate's 7 legs on one account, piggy floor of the sum); family median = the median over")
    A("    the family's candidates of the portfolio income, floor and yearly; word = the family median against the control portfolio")
    A("era   family     |  n | income   floor yearly  orders | d income  d floor  word   | candidates won/lost/tie/split")
    for era, r in CP.items():
        if "control" not in r:
            continue
        cm = r["control"]
        A("%-5s %-10s | %2s | %7.0f %7.0f %6s %7d |" % (era, "control", "-", cm["income"], cm["floor"], _f(cm["yearly"]), cm["orders"]))
        for fam, ids in fams.items():
            ids = [i for i in ids if i in r]
            if not ids:
                continue
            ys = [r[i]["yearly"] for i in ids if r[i]["yearly"] is not None]
            fm = {"income": float(np.median([r[i]["income"] for i in ids])), "floor": float(np.median([r[i]["floor"] for i in ids])),
                  "yearly": float(np.median(ys)) if ys else None, "orders": float(np.median([r[i]["orders"] for i in ids]))}
            ws = [R.word(cm, r[i]) for i in ids]
            A("%-5s %-10s | %2d | %7.0f %7.0f %6s %7.0f | %+8.0f %+8.0f %-6s | %d/%d/%d/%d" % (
                era, fam, len(ids), fm["income"], fm["floor"], _f(fm["yearly"]), fm["orders"], fm["income"] - cm["income"], fm["floor"] - cm["floor"],
                R.word(cm, fm), ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split")))
    A("")
    CPd = cand_portfolios(S, cands, tag, drop_top=True)
    A("B6b. THE SAME PORTFOLIO WITHOUT THE ERA'S TOP LEG (the leg with the largest |median effect| of all 48 on that era, recomputed by rule;")
    A("     the unit of evidence is the leg - a pooled gain carried by one leg is that leg's property)")
    A("era   dropped | family     |  n | income   floor yearly  orders | d income  d floor  word   | candidates won/lost/tie/split")
    for era, r in CPd.items():
        if "control" not in r:
            continue
        cm = r["control"]
        dropped = sorted(set(LIVE) - set(r["_legs"].split(",")))
        A("%-5s %-7s | %-10s | %2s | %7.0f %7.0f %6s %7d |" % (era, ",".join(dropped)[:7], "control", "-", cm["income"], cm["floor"], _f(cm["yearly"]), cm["orders"]))
        for fam, ids in fams.items():
            ids = [i for i in ids if i in r]
            if not ids:
                continue
            ys = [r[i]["yearly"] for i in ids if r[i]["yearly"] is not None]
            fm = {"income": float(np.median([r[i]["income"] for i in ids])), "floor": float(np.median([r[i]["floor"] for i in ids])),
                  "yearly": float(np.median(ys)) if ys else None, "orders": float(np.median([r[i]["orders"] for i in ids]))}
            ws = [R.word(cm, r[i]) for i in ids]
            A("%-5s %-7s | %-10s | %2d | %7.0f %7.0f %6s %7.0f | %+8.0f %+8.0f %-6s | %d/%d/%d/%d" % (
                era, "", fam, len(ids), fm["income"], fm["floor"], _f(fm["yearly"]), fm["orders"], fm["income"] - cm["income"], fm["floor"] - cm["floor"],
                R.word(cm, fm), ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split")))
    A("")
    A("B7. PREDICTIONS Z1-Z5 (docs/tasks.yaml T-660 predict_search_1104, written 04.11.2026 21:41 before any number)")
    PZ = {"Z1": (0.65, "the ranking pre-check FORBIDS ranking the schedules on at least 5 of 7 legs"),
          "Z2": (0.60, "the family median of all schedules loses or ties the control on the 7-leg portfolio on both early and mid"),
          "Z3": (0.55, "lot / knee-multiplier-raising schedules, as a family, raise income AND floor together, the yearly within the tie band"),
          "Z4": (0.60, "on the judging half the top-half median (ranked on the selection half) is not better than the random-half median"),
          "Z5": (0.70, "no schedule family gets the word ЗАКОН on both early and mid")}
    for cid, st, why in score_z(S, cands, RK, FJ, CP, fams):
        A("  %s p=%.2f %s: %s -> %s" % (cid, PZ[cid][0], st, PZ[cid][1], why))
    A("")
    A("B8. PER CANDIDATE: delta yearly (candidate - control) per leg-era, and over the 21 judged leg-eras the paired count and the median of")
    A("    orders candidate / control (the trades column of the search; per-cell income, floor and trades are in logs/t660/sched_*.json)")
    keys = [k for k in sorted(S, key=lambda x: _key((x, None))) if S[k]["valid"]]
    A("cand  family    | " + " ".join("%7s" % (k[0] + k[1][:1]) for k in keys) + " | w/l/t/s     orders x")
    for c in cands:
        i = c["id"]
        cells = []
        ws = []
        orr = []
        for k in keys:
            cc = S[k]
            x = cc["cands"].get(i)
            cy = cc["control"]["money"]["yearly"]
            cells.append("%+7.3f" % (x["money"]["yearly"] - cy) if x and x["money"]["yearly"] is not None and cy is not None else "      -")
            if x:
                ws.append(x["word"])
                if cc["control"]["stats"]["orders"]:
                    orr.append(x["stats"]["orders"] / cc["control"]["stats"]["orders"])
        A("%-5s %-9s | %s | %2d/%2d/%2d/%2d  %.3f" % (i, family(c), " ".join(cells), ws.count("won"), ws.count("lost"), ws.count("tie"),
                                                     ws.count("split"), float(np.median(orr)) if orr else float("nan")))
    A("")
    A("B9. ONE TABLE PER LEG-ERA (scripts/verdict_table.py): the control and the family medians (median income, floor and trades over the")
    A("    family's candidates; a median row is a reference, not a run)")
    for (sym, era), c in sorted(S.items(), key=_key):
        if not c["valid"]:
            continue
        rows = []
        d1 = c["window"][1]
        cm = c["control"]["money"]
        rows.append(("control", {"net_profit_liquidation": cm["income"], "equity_max_drawdown": cm["floor"], "trades": c["control"]["stats"]["orders"],
                                 "cycles": c["control"]["stats"]["baskets"]},
                     [{"profit": cm["closed"], "closed": True, "close_time": d1}, {"profit": cm["terminal"], "closed": False, "open_time": ""}]))
        for fam, ids in fams.items():
            if not ids:
                continue
            fm = fam_median_money(c, ids)
            rows.append(("fam " + fam, {"net_profit_liquidation": fm["income"], "equity_max_drawdown": fm["floor"], "trades": int(round(fm["orders"])),
                                        "cycles": int(round(fm["baskets"]))},
                         [{"profit": fm["income"], "closed": True, "close_time": d1}]))
        A("")
        A("## %s %s (schedule families)" % (sym, era))
        A(VT.render(rows, date_to=d1, deposit=1e12, title="%s %s, %s..%s" % (sym, era, c["window"][0], c["window"][1])).rstrip())
    return L


def sched_mini_lines(S1: dict, cands: list) -> list:
    """The judged mini-run of the search: stage 2 / 3 fire, and a 3-stage schedule differs from the same schedule cut to stage 1."""
    out = []
    for k, c in S1.items():
        out.append("%s %s: control t653 %s, gaps %.4f/%.4f/%.4f; fixed arms as 1-stage schedules: %s" % (
            k[0], k[1], c["check"]["t653_why"], c["check"]["gap"]["income"], c["check"]["gap"]["floor"], c["check"]["gap"]["cycles"],
            ", ".join("%s %s" % (a, v["why"]) for a, v in c["fixed"].items())))
        for x in cands:
            r = c["cands"].get(x["id"])
            if r is None:
                continue
            out.append("  %-9s stages %d: yearly %s (control %s), income %.0f floor %.0f orders %d; boosted opens per stage %s; side-time share per "
                       "stage %s" % (x["id"], len(x["stages"]), _f(r["money"]["yearly"]), _f(c["control"]["money"]["yearly"]), r["money"]["income"],
                                     r["money"]["floor"], r["stats"]["orders"], r["stage_opens"][:len(x["stages"])],
                                     " ".join("%.4f" % v for v in r["stage_share"])))
        three = [x for x in cands if len(x["stages"]) == 3 and not x["id"].endswith("_cut1")]
        for x in three:
            r, rc = c["cands"].get(x["id"]), c["cands"].get(x["id"] + "_cut1")
            if r is None or rc is None:
                continue
            fired = r["stage_opens"][1] > 0 and r["stage_opens"][2] > 0 and r["stage_share"][1] > 0 and r["stage_share"][2] > 0
            differs = (r["money"]["income"] != rc["money"]["income"]) or (r["money"]["floor"] != rc["money"]["floor"]) or (r["stats"]["orders"] != rc["stats"]["orders"])
            out.append("  JUDGED %s: stage 2 and 3 fire (opens %s, shares %s): %s; differs from its stage-1 cut (income %.2f vs %.2f, floor %.2f vs %.2f, "
                       "orders %d vs %d): %s" % (x["id"], r["stage_opens"], " ".join("%.4f" % v for v in r["stage_share"]), "yes" if fired else "NO",
                                                 r["money"]["income"], rc["money"]["income"], r["money"]["floor"], rc["money"]["floor"],
                                                 r["stats"]["orders"], rc["stats"]["orders"], "yes" if differs else "NO"))
    return out


def mini_cands(cands: list) -> list:
    """4 candidates for the judged mini-run: the first three and the first 3-stage one (or the 4th), plus the 3-stage one cut to stage 1."""
    pick = cands[:3]
    three = next((c for c in cands if len(c["stages"]) == 3), None)
    pick = pick + [three if three is not None and three not in pick else cands[3]]
    t3 = next(c for c in pick if len(c["stages"]) == 3) if any(len(c["stages"]) == 3 for c in pick) else None
    return pick + ([cut(t3, 1)] if t3 else [])


# ----------------------------------------------------------------------------- one cell
def cell(sym: str, era: str, views, log=print, arms=ARMS, pre=None) -> dict:
    t0 = time.time()
    src, tp, real = pre if pre is not None else load_inputs(sym, era, views, log)
    years = (T._s(src["b"]) - T._s(src["a"])) / T.YEAR
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rowsd, geod = {}, {}
    for side in SIDES:
        rowsd[side] = T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True)
        geod[side] = side_geo_x(tp, src["cfg"], side, rowsd[side])
    C = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "years": years, "ticks": tp["N"], "cinfo": tp["cinfo"],
         "doc": src.get("doc") if isinstance(src.get("doc"), str) else None, "K": KT, "arms": {},
         "real": {k: v for k, v in real.items() if k not in ("opens", "closed", "worst")}}
    ts = time.time()
    ref = T.pair_run(tp, geod, rowsd, fl2)
    log("[t660] %s %s t653 kernel (%.0f s)" % (sym, era, time.time() - ts))
    legs, runs_all, st_all = {}, {}, {}
    for arm in arms:
        ts = time.time()
        runs, info = hs_run(tp, geod, rowsd, fl2, MODE[arm], KT)
        st = trig_stats(tp, runs, info)
        if arm == "control":
            ok, why = R.identical(ref, runs)
            ex = T.exact_match(tp, runs, real)
            mo0 = T.money(T.toy_leg(tp, runs), years)
            toy = {"income": mo0["income"], "floor": mo0["floor"], "baskets": sum(int(r["close"].size) for r in runs.values())}
            C["check"] = {"t653_identical": ok, "t653_why": why, "exact": ex, "gap": T.gaps(toy, real), "toy": toy,
                          "doc": {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"], "orders": real["orders"]}}
            del ref
        leg = T.toy_leg(tp, runs)
        mo = R.money_of(leg, years)
        C["arms"][arm] = {"money": mo, "stats": run_stats(runs), "trig": st}
        if arm != "control":
            C["arms"][arm]["proof"] = proof(tp, runs_all["control"], st_all["control"], runs, st)
        legs[arm] = leg
        runs_all[arm] = runs
        st_all[arm] = st
        pf = C["arms"][arm].get("proof")
        log("[t660] %s %s %-7s income %.0f floor %.0f yearly %s orders %d baskets %d | trigger share sell %.3f buy %.3f union %.3f episodes "
            "%d/%d opens-while-trig %d/%d boosted %d (deep %d, profit %.0f) | first boost %s proof %s (%.0f s)" % (
                sym, era, arm, mo["income"], mo["floor"], _f(mo["yearly"]), C["arms"][arm]["stats"]["orders"], C["arms"][arm]["stats"]["baskets"],
                st["share"]["short"], st["share"]["long"], st["union_share"], st["episodes"]["short"], st["episodes"]["long"],
                st["opens_while_trig"]["short"], st["opens_while_trig"]["long"], st["boosted"]["n"], st["boosted"]["deep"], st["boosted"]["profit"],
                st["first_boost"], (pf["ok"] if pf else "-"), time.time() - ts))
    ck = C["check"]
    C["valid"] = bool(ck["t653_identical"] and ck["gap"]["income"] <= 0.001 and ck["gap"]["floor"] <= 0.001 and ck["gap"]["cycles"] <= 0.001)
    log("[t660] %s %s CONTROL CHECK: t653 kernel %s; engine document income %.0f / %.0f floor %.0f / %.0f cycles %d / %d; exact baskets "
        "%d of %d (%.4f), max profit diff %.2f -> %s" % (sym, era, ck["t653_why"], ck["toy"]["income"], real["income"], ck["toy"]["floor"],
                                                         real["floor"], ck["toy"]["baskets"], real["cycles"], ck["exact"]["hit"], ck["exact"]["n"],
                                                         ck["exact"]["share"] or 0.0, ck["exact"]["dmax"], "judged" if C["valid"] else "NOT JUDGED"))
    for arm in arms:
        if arm == "control":
            continue
        C["arms"][arm]["word"] = R.word(C["arms"]["control"]["money"], C["arms"][arm]["money"])
        C["arms"][arm]["half"] = R.half_moved(C["arms"]["control"]["money"], C["arms"][arm]["money"])
    C["seconds"] = time.time() - t0
    os.makedirs(CACHE, exist_ok=True)
    with io.open(os.path.join(CACHE, "cell_%s_%s.json" % (sym, era)), "w", encoding="utf-8") as f:
        json.dump(C, f, ensure_ascii=False, indent=1, default=str)
    with gzip.open(os.path.join(CACHE, "legs_%s_%s.json.gz" % (sym, era)), "wt", encoding="utf-8") as f:
        json.dump(legs, f)
    log("[t660] %s %s done in %.0f s" % (sym, era, C["seconds"]))
    if KEEP is not None:
        for a in JUDGED:
            if a in runs_all:
                KEEP[(sym, era, a)] = runs_all[a]
    del tp, runs_all
    return C


def run_cells(syms, eras, log=print) -> None:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    for era in eras:
        for sym in syms:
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
                if (era != "all" and e != era) or not c["valid"]:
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


def score(C: dict, J: dict, P: dict) -> list:
    out = []
    V = {k: c for k, c in C.items() if c["valid"]}
    n = len(V)
    # H1
    if len(P) < 3 or ("L", "early") not in J:
        out.append(("H1", "NOT SCOREABLE", "portfolio on %d eras" % len(P)))
    else:
        low = [e for e in ERAS if P[e]["L"]["floor"] < P[e]["control"]["floor"]]
        laws = [(e, J[("L", e)]["verdict"]) for e in ERAS if _law(J[("L", e)]["verdict"])]
        st = "HIT" if (len(low) >= 2 and not laws) else ("HALF (floor clause hit, a ЗАКОН word)" if len(low) >= 2 else
                                                          ("HALF (floor clause missed, no ЗАКОН)" if not laws else "MISS"))
        out.append(("H1", st, "L portfolio floor lower on %d of 3 eras (%s); L words: %s" % (
            len(low), "; ".join("%s %+.0f" % (e, P[e]["L"]["floor"] - P[e]["control"]["floor"]) for e in ERAS),
            "; ".join("%s %s" % (e, J[("L", e)]["verdict"]) for e in ERAS))))
    # H2
    w = [c["arms"]["T"]["word"] for c in V.values()]
    out.append(("H2", "NOT SCOREABLE" if n < 21 else ("HIT" if w.count("lost") >= 11 else "MISS"),
                "T lost on %d of %d judged leg-eras (won %d, tie %d, split %d); needed >= 11" % (
                    w.count("lost"), n, w.count("won"), w.count("tie"), w.count("split"))))
    # H3
    w = [c["arms"]["S"]["word"] for c in V.values()]
    out.append(("H3", "NOT SCOREABLE" if n < 21 else ("HIT" if w.count("tie") >= 12 else "MISS"),
                "S tied on %d of %d judged leg-eras (won %d, lost %d, split %d); needed >= 12" % (
                    w.count("tie"), n, w.count("won"), w.count("lost"), w.count("split"))))
    # H4
    ws = [(k, j["verdict"]) for k, j in J.items() if k[1] in ERAS]
    bad = [(k, v) for k, v in ws if v not in ("СВОЙСТВО ПАРЫ", "НИЧЕГО")]
    out.append(("H4", "NOT SCOREABLE" if len(ws) < 12 else ("HIT" if not bad else "MISS"),
                "%d words of %d are not СВОЙСТВО ПАРЫ / НИЧЕГО%s" % (len(bad), len(ws), (": " + "; ".join("%s %s: %s" % (k[0], k[1], v) for k, v in bad)) if bad else "")))
    # H5 (control: the union of the two sides' trigger time over the tape span)
    sh = {k: c["arms"]["control"]["trig"]["union_share"] for k, c in V.items()}
    per_leg = {s: float(np.mean([v for (ss, _e), v in sh.items() if ss == s])) for s in LIVE if any(ss == s for ss, _e in sh)}
    nl = sum(1 for v in per_leg.values() if v < 0.20)
    ne = sum(1 for v in sh.values() if v < 0.20)
    st = "NOT SCOREABLE" if n < 21 else ("HIT" if 2 * nl > len(per_leg) else "MISS")
    out.append(("H5", st, "control trigger union share < 0.20 on %d of %d legs (mean over eras: %s) and on %d of %d leg-eras" % (
        nl, len(per_leg), ", ".join("%s %.3f" % (s, v) for s, v in per_leg.items()), ne, len(sh))))
    return out


# ----------------------------------------------------------------------------- rendering
def _key(kv):
    return (ERAS.index(kv[0][1]), LIVE.index(kv[0][0]))


def vt_rows(c: dict) -> list:
    rows = []
    d1 = c["window"][1]
    for arm in ARMS:
        a = c["arms"][arm]
        m = a["money"]
        cyc = [{"profit": m["closed"], "closed": True, "close_time": d1}, {"profit": m["terminal"], "closed": False, "open_time": ""}]
        rows.append((arm, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": a["stats"]["orders"],
                           "cycles": a["stats"]["baskets"]}, cyc))
    return rows


def mini_lines(c) -> list:
    if c is None:
        return ["(the mini-run cell is not in the cache)"]
    out = []
    ck = c["check"]
    out.append("control check: t653's own kernel %s; engine document income %.0f / floor %.0f / cycles %d, control %.0f / %.0f / %d; exact "
               "baskets %d of %d, max profit difference %.2f" % (ck["t653_why"], ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"],
                                                                 ck["toy"]["income"], ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"],
                                                                 ck["exact"]["n"], ck["exact"]["dmax"]))
    t0 = c["arms"]["control"]["trig"]
    out.append("control trigger: share of time sell-side triggered (buy holds %d+) %.4f, buy-side triggered %.4f, union %.4f; episodes %d / %d; "
               "opens while triggered (would be boosted) sell %d buy %d; first such open %s" % (
                   KT, t0["share"]["short"], t0["share"]["long"], t0["union_share"], t0["episodes"]["short"], t0["episodes"]["long"],
                   t0["opens_while_trig"]["short"], t0["opens_while_trig"]["long"], t0["first_trig_open"]))
    for arm in JUDGED:
        a = c["arms"][arm]
        p = a["proof"]
        dv = p.get("divergence")
        tg = a["trig"]
        out.append("%s: boosted opens %d (closed %d, open at the end %d; mean knees %s, %d+ knees %d, booked %.0f); first boosted open %s; "
                   "first differing hour %s (lag %s h); first differing closing event (close tick, side, open tick, levels, profit, kind): "
                   "control %s, arm %s -> %s" % (
                       arm, tg["boosted_opens"]["short"] + tg["boosted_opens"]["long"], tg["boosted"]["n"],
                       tg["boosted_open_end"]["short"] + tg["boosted_open_end"]["long"], _f(tg["boosted"]["levels_mean"], 2), KT,
                       tg["boosted"]["deep"], tg["boosted"]["profit"], p.get("first_boost"), p.get("first_hour_diff"), p.get("hour_lag"),
                       tuple(dv["control"]) if dv and dv["control"] else "-", tuple(dv["arm"]) if dv and dv["arm"] else "-",
                       "PROOF OK" if p["ok"] else "PROOF FAILED"))
        out.append("  " + p["why"])
    return out


def render(C: dict, mini=None, stamp: str = "") -> str:
    import verdict_table as VT
    import leg_or_law as LL
    J = judge(C)
    P = portfolio(C)
    S = score(C, J, P)
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t660_healthy_side.py --report, %s (by date); imports scripts/t653_toy_fidelity.py (not edited): sources," % stamp)
    A("  tape_inputs, build_rows, side_geo, pair_run (the bit-identity reference), toy_leg, real_row, exact_match, gaps; the kernel is")
    A("  t653's _pair_py carried into the script with the coupling rule (mode 0 pinned to t653 bit for bit on every cell); reuses")
    A("  scripts/t640_replica.py's identity check, money (t508_floor_levers.measure: piggy floor t354_short_ladder.piggy_capital on")
    A("  t268_mutual_aid.withdrawal_machine mode tp, liquidation income) and verdict code (t640_own_take.word / half_moved, first_divergence);")
    A("  scripts/leg_or_law.py, scripts/verdict_table.py; cells logs/t660/cell_*.json. Tie band %.2f x |control yearly|, material %.2f." % (TIE, MATERIAL))
    A("  Compute: run LOCALLY in ONE process (the farm's python has no numba, 04.11 21:45 by date; nothing installed there).")
    A("T-660: THE HEALTHY SIDE REACTS TO THE SINKING SIDE - while the opposite side holds %d+ filled knees, the healthy side's NEW baskets get" % KT)
    A("  lot x2 (L), take x2 (T), step x2 (S) or lot and take x2 (LT); 7 legs x 3 eras on the faithful replica. Eras: early 2010-05-20..2014-12-01,")
    A("  mid 2015-01-20..2022-05-01 (T-629 farm documents, per-side walk), ours 2022-06-01..2026-07-15 (T215_ROBO controls, interleaved walk;")
    A("  IN-SAMPLE for the champions - read early and mid first). A hypothetical EA feature: nothing goes live, the operator decides.")
    A("")
    A("1. THE RULE AS RUN (chosen before any number)")
    for line in RULE_TEXT:
        A("  " + line)
    A("")
    A("2. CONTROL REPRODUCTION (mode 0 against t653's own kernel: every array and counter bit for bit; against the engine document:")
    A("   t653.exact_match = same side, open second, close second, levels; gaps = |control - document| / |document|)")
    A("leg     era   | t653 kernel    | doc income   floor cycles orders | control income   floor cycles | exact baskets          dmax | gaps i/f/c        | judged")
    for (sym, era), c in sorted(C.items(), key=_key):
        ck = c["check"]
        A("%-7s %-5s | %-14s | %10.0f %7.0f %6d %6d | %14.0f %7.0f %6d | %5d of %5d (%.4f) %5.2f | %.3f %.3f %.3f | %s" % (
            sym, era, ck["t653_why"][:14], ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["doc"]["orders"], ck["toy"]["income"],
            ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"], ck["exact"]["share"] or 0.0, ck["exact"]["dmax"],
            ck["gap"]["income"], ck["gap"]["floor"], ck["gap"]["cycles"], "yes" if c["valid"] else "NO"))
    nv = sum(1 for c in C.values() if c["valid"])
    A("  judged = bit-identical to t653 AND income, floor and cycles within 0.1 percent of the document: %d of %d cells." % (nv, len(C)))
    A("")
    if mini is not None:
        A("3. THE JUDGED MINI-RUN (%s %s, run first; the numbers are the cell's own)" % mini)
        for line in mini_lines(C.get(mini)):
            A("  " + line)
        A("")
    A("4. THE TRIGGER (control: the time the OTHER side holds %d+ filled knees over the tape span; sell trig = the buy side is deep;" % KT)
    A("   episodes = opposite baskets that reached %d knees; would-boost = control opens while triggered). Per arm: boosted baskets closed, mean" % KT)
    A("   knees, deep = %d+ knees (the healthy side became the next hang), booked profit of the boosted baskets, proof = first divergence not" % KT)
    A("   before the first boosted open")
    A("leg     era   | sell trig  buy trig  union | episodes s/b | would-boost s/b | L bk knees deep  profit | T bk knees deep  profit | S bk knees deep  profit | LT bk knees deep  profit | proof")
    for (sym, era), c in sorted(C.items(), key=_key):
        t0 = c["arms"]["control"]["trig"]
        seg = []
        for arm in JUDGED:
            b = c["arms"][arm]["trig"]["boosted"]
            seg.append("%4d %5s %4d %7.0f" % (b["n"], _f(b["levels_mean"], 2), b["deep"], b["profit"]))
        pr = "".join("y" if c["arms"][a]["proof"]["ok"] else "N" for a in JUDGED)
        A("%-7s %-5s | %9.4f %9.4f %6.4f | %5d / %-5d | %6d / %-6d | %s | %s | %s | %s  | %s" % (
            sym, era, t0["share"]["short"], t0["share"]["long"], t0["union_share"], t0["episodes"]["short"], t0["episodes"]["long"],
            t0["opens_while_trig"]["short"], t0["opens_while_trig"]["long"], seg[0], seg[1], seg[2], seg[3], pr))
    A("")
    A("5. THE VERDICT TABLE (paired, per leg-era: arm against control on the SAME replica, tape and window; income = liquidation, floor = piggy,")
    A("   yearly = income / years / floor; trades = orders closed (sum of levels), bk = closed baskets; word = t640_own_take.word; half = the")
    A("   half that moved more, relative; d = arm minus control, percent of a positive base)")
    A("leg     era   arm     | control income   floor yearly orders    bk | arm yearly  d income        d floor         orders    bk word  half")
    for (sym, era), c in sorted(C.items(), key=_key):
        p = c["arms"]["control"]
        pm = p["money"]
        for k, arm in enumerate(JUDGED):
            a = c["arms"][arm]
            m = a["money"]
            head = "%14.0f %7.0f %6s %6d %5d" % (pm["income"], pm["floor"], _f(pm["yearly"]), p["stats"]["orders"], p["stats"]["baskets"]) if k == 0 \
                else " " * 42
            A("%-7s %-5s %-7s | %s | %10s  %-15s %-15s %6d %5d %-5s %-6s%s" % (
                sym if k == 0 else "", era if k == 0 else "", arm, head, _f(m["yearly"]), _d(m["income"] - pm["income"], pm["income"]),
                _d(m["floor"] - pm["floor"], pm["floor"]), a["stats"]["orders"], a["stats"]["baskets"], a["word"], a["half"],
                "" if c["valid"] else "  (NOT JUDGED)"))
    A("")
    A("   paired count (judged cells): won / lost / tie / split; and which half moved more among the non-ties")
    for arm in JUDGED:
        parts = []
        for era in ERAS + ("all",):
            sel = [c["arms"][arm] for (s, e), c in C.items() if c["valid"] and (era == "all" or e == era)]
            ws = [a["word"] for a in sel]
            hm = [a["half"] for a in sel if a["word"] != "tie"]
            parts.append("%s %d/%d/%d/%d (half: income %d, floor %d)" % (era, ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split"),
                                                                       hm.count("income"), hm.count("floor")))
        A("   %-3s %s" % (arm, "; ".join(parts)))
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
        A("  %-3s %-5s %s" % (arm, era, "  ".join("%s %+.3f" % (s, v) for s, v in sorted(j["effects"].items()))))
    A("")
    A("7. THE 7-LEG ONE-ACCOUNT PORTFOLIO PER ERA (t508 _joint_leg: the legs' hourly floating and margin summed on one account, cycles pooled;")
    A("   piggy floor of the sum; orders = sum of the legs' orders)")
    A("era   | arm     | income   floor yearly  orders | d income   d floor  word  half")
    for era, row in P.items():
        for arm in ARMS:
            m = row[arm]
            ex = "" if arm == "control" else "| %+9.0f %+9.0f %-5s %s" % (m["income"] - row["control"]["income"], m["floor"] - row["control"]["floor"],
                                                                         m["word"], m["half"])
            A("%-5s | %-7s | %7.0f %7.0f %6s %7d %s" % (era, arm, m["income"], m["floor"], _f(m["yearly"]), m["orders"], ex))
    A("")
    A("8. PREDICTIONS (docs/tasks.yaml T-660 predict_1104, written 04.11.2026 21:33 before any number; a word starting with ЗАКОН counts as a law)")
    pd_ = {p[0]: p for p in PRED}
    for cid, st, why in S:
        A("  %s p=%.2f %s: %s -> %s" % (cid, pd_[cid][1], st, pd_[cid][2], why))
    A("")
    for line in worst_lines(C):
        A(line)
    A("")
    A("9. READING")
    for line in READING_EXTRA or ["(the reading is written after the numbers: logs/t660/reading.txt)"]:
        A("  " + line)
    A("")
    A("10. THE ONE TABLE PER LEG-ERA (scripts/verdict_table.py; control = the replica; its words need a win under BOTH extremes of the cut)")
    A("   cost book: the replica pays what the engine document paid - fills at bid / ask of the tape, commission 0.001 percent per deal,")
    A("   spec swap per order per rollover (Thursday x3); the header line below is the helper's own (no card passed: the arms are replica runs)")
    for (sym, era), c in sorted(C.items(), key=_key):
        A("")
        A("## %s %s%s" % (sym, era, "" if c["valid"] else " (NOT JUDGED: the control check failed)"))
        A(VT.render(vt_rows(c), date_to=c["window"][1], deposit=1e12, title="%s %s, %s..%s" % (sym, era, c["window"][0], c["window"][1])).rstrip())
    return "\n".join(L) + "\n"


READING_EXTRA: list = []      # the hand-written reading, filled after the numbers are seen (render reads logs/t660/reading.txt)

RULE_TEXT = [
    "trigger: side h is triggered while the OPPOSITE side's live basket holds %d or more FILLED knees (market orders incl. filled op_stop" % KT,
    "  rungs; unfilled pending rungs not counted); released when that basket closes (a live basket's knee count never falls otherwise).",
    "read at the open: the trigger is read when side h opens a NEW basket (tick order: SELL then BUY on every tick); that basket is BOOSTED",
    "  until its own close whatever the other side does; baskets already open when the trigger starts are NOT changed (new baskets only).",
    "L: the boosted basket's first lot = base x2, the ladder compounds from it: lot(n) = round_half_away(min(M(n), cap) x 2 x base, 0.01) at",
    "  the row's current factor (the cap is a coefficient of the base lot); its op_stop rungs take the doubled tier lots.",
    "T: the boosted basket's take = take_pips(n) at the row's take BASE x2 (tier corrections and the level-3 fixed take unchanged), at the",
    "  open and re-priced at every landed row with 2 x the new take base (the engine scales the base, not the add-ons).",
    "S: the boosted basket's step = step(n) at the row's step BASE x2 (tier add-ons unchanged) for its knees, gap rungs and alignment,",
    "  following the row's current step base; no range clamp on the doubled values.",
    "LT: L and T together. control: the replica; the trigger is counted (time share, episodes, would-boost opens), nothing changes.",
    "Everything else (rows, ADX gate, vol / spread gates, market-closed windows, op_stop ladder, the interleaved walk on ours) as t653 S5.",
]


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

    # 1. the doubled tables
    lc = T.lot_ladder(cfg, "long", 2.0)
    lx = lot_ladder_x(cfg, "long", 2.0)
    check(lc[:4] == [0.01, 0.02, 0.03, 0.03] and lx[:4] == [0.02, 0.04, 0.06, 0.06],
          "lots: control %s, x2 %s (the cap 3 x base doubles with the base)" % (lc[:4], lx[:4]))
    cfg2 = dict(cfg, grid_add_pips_base_buy=3, take_proffit_level1_base_buy=3, take_proffit_level1_corr_base_buy=-2)
    g = add_x(T.geometry(cfg2, "long", {10}, {10}, {2001}, 2.0), cfg2, "long", {10}, {10}, {2001}, 2.0)
    check(g["STEP"][10, 2] == 10 and g["STEPX"][10, 2] == 20 and g["STEP"][10, 7] == 16 and g["STEPX"][10, 7] == 26,
          "step x2: the base doubles, the tier add-on does not (level 7: %d -> %d)" % (g["STEP"][10, 7], g["STEPX"][10, 7]))
    check(g["TAKE"][10, 1] == 10 and g["TAKEX"][10, 1] == 20 and g["TAKE"][10, 5] == 4 and g["TAKEX"][10, 5] == 14,
          "take x2: the base doubles, the correction does not (5 knees: %d -> %d)" % (g["TAKE"][10, 5], g["TAKEX"][10, 5]))
    lx1 = lot_ladder_x(dict(cfg, lots_base_buy=0.03), "long", 1.5)
    check(lx1[:3] == [0.06, T._rha(0.06 * 1.5, 2), T._rha(0.06 * 2.25, 2)], "lots x2 round half away at 0.01 from the doubled base: %s" % lx1[:3])

    # 2. tapes
    def mk(prices_bid, spread_pts=10, t0=10 ** 18, dt_ns=3600 * 10 ** 9):
        bid = np.array(prices_bid, dtype=float)
        ask = bid + spread_pts * point
        tn = t0 + np.arange(bid.size, dtype=np.int64) * dt_ns
        hours = tn // (3600 * 10 ** 9)
        uh, hid_ = np.unique(hours, return_inverse=True)
        return {"tn": tn, "bid": bid, "ask": ask, "rng": T._m1_range(tn, bid, point), "spr": np.full(bid.size, spread_pts, dtype=np.int64),
                "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid_.astype(np.int64), "H": int(uh.size), "N": int(bid.size),
                "point": point, "digits": 5, "t_end": int(tn[-1]) + 1, "hour_s": uh * 3600}

    def geo_for(side, rows):
        steps = {10} | set(int(x) for x in rows["step"][rows["ofo"] == 1])
        takes = {10} | set(int(x) for x in rows["take"][rows["ofo"] == 1])
        mis = {2001} | set(int(x) for x in rows["mi"][rows["ofo"] == 1])
        g0 = T.geometry(cfg, side, steps, takes, mis, 2.0)
        g0.update({"buy": side == "long", "C": 100000.0, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001,
                   "swR": np.zeros(0, dtype=np.int64), "swC": np.zeros(1), "swpts": 0.0})
        gx = add_x(g0, cfg, side, steps, takes, mis, 2.0)
        gx["sets"] = (steps, takes, mis, 2.0)
        return gx

    no_rows = {"at": np.zeros(0, dtype=np.int64), "ofo": np.zeros(0, dtype=np.int64), "step": np.zeros(0, dtype=np.int64),
               "take": np.zeros(0, dtype=np.int64), "mi": np.zeros(0, dtype=np.int64), "n_rows": 0, "trend_rows": 0, "vr_med": None}
    flat = dict(adaptive=0, adx=0, vol=0, closed=0)
    # the scenario: price falls 12 pips an hour (buy sinks, sell closes every hour), a 15-pip bounce, a fall, a jump up, a fall
    px = [1.0000 - 0.0012 * k for k in range(10)] + [0.9907, 0.9870, 1.0100, 0.9800, 0.9800]
    tpk = mk(px)
    geo = {s: geo_for(s, no_rows) for s in SIDES}
    rws = {s: no_rows for s in SIDES}
    res = {}
    for arm in ARMS:
        for nbx in (True, False):
            res[(arm, nbx)] = hs_run(tpk, geo, rws, flat, MODE[arm], KT, use_numba=nbx)
    for arm in ARMS:
        a, b = res[(arm, True)][0], res[(arm, False)][0]
        same = all(np.array_equal(a[s][k], b[s][k]) for s in SIDES for k in ("open", "close", "levels", "profit", "kind", "fl", "mg")) and \
            all(a[s]["xc"] == b[s]["xc"] and a[s]["ctr"] == b[s]["ctr"] for s in SIDES) and res[(arm, True)][1] == res[(arm, False)][1]
        check(same, "numba = python for arm %s" % arm)
    ref = T.pair_run(tpk, geo, rws, flat)
    ok, why = R.identical(ref, res[("control", True)][0])
    check(ok, "mode 0 = t653's own kernel on the scenario tape (%s)" % why)

    def sell(arm):
        r = res[(arm, True)][0]["short"]
        return list(zip(r["open"].tolist(), r["close"].tolist(), r["levels"].tolist(), r["kind"].tolist())), r["profit"]
    c_ev, c_pr = sell("control")
    check(c_ev == [(k, k + 1, 1, 0) for k in range(9)] + [(9, 11, 2, 0), (11, 13, 2, 0)],
          "control sell baskets by hand: one per hour t0..t9, the t9 basket adds at the 15-pip bounce and closes 2 knees at t11, the t11 "
          "basket adds at the jump and closes 2 knees at t13 (%s)" % c_ev[8:])
    xc0 = res[("control", True)][0]["short"]["xc"]
    info0 = res[("control", True)][1]
    check(xc0["first_trig_open_tick"] == 8 and xc0["opens_while_trig"] == 3 and xc0["boosted_opens"] == 0 and xc0["episodes"] == 1,
          "control trigger: the buy side reaches 8 knees at t7 (sell acts first, so the t7 sell open sees 7); would-boost sell opens t8, t9, "
          "t11 (3), none at t13 after the buy closed at t12; one episode; nothing boosted (%s)" % xc0)
    check(info0["trig_ns"]["short"] == 5 * 3600 * 10 ** 9 and info0["trig_ns"]["long"] == 0 and info0["union_ns"] == 5 * 3600 * 10 ** 9,
          "trigger clock by hand: the sell side triggered from the end of t7 to the end of t11 = 5 hours; the buy side never")
    l_ev, l_pr = sell("L")
    check([e[:3] for e in l_ev] == [e[:3] for e in c_ev] and [e[3] for e in l_ev] == [0] * 8 + [1, 1, 1],
          "L: the same sell path; the t7 basket (open before the trigger) plain, the t8 / t9 / t11 baskets boosted")
    ratio_ok = all(abs(l_pr[k] - 2.0 * c_pr[k]) <= 0.021 for k in (8, 9, 10)) and all(l_pr[k] == c_pr[k] for k in range(8))
    check(ratio_ok, "L: the boosted baskets book twice the control's profit (lots 0.02 / 0.04, commission per deal rounded): %s vs %s" % (
        [round(x, 2) for x in l_pr[8:]], [round(x, 2) for x in c_pr[8:]]))
    t_ev, t_pr = sell("T")
    check(t_ev == [(k, k + 1, 1, 0) for k in range(8)] + [(8, 11, 1, 1), (11, 13, 2, 1)],
          "T: the t8 basket's take is 20 pips - it misses t9 (12 pips) and the bounce, closes at t11; the t11 basket boosted, closes 2 knees "
          "at t13 (%s)" % t_ev[7:])
    # by hand: the t8 sell at bid 0.9904 closed at ask 0.9871 at t11, lot 0.01, C 100000, commission 0.01 per deal
    hand = round((0.9904 - 0.9871) * 100000 * 0.01 - 0.01 - 0.01, 2)
    check(abs(t_pr[8] - hand) < 1e-6, "T: the t8 basket's booked profit by hand %.2f = %.2f" % (hand, t_pr[8]))
    s_ev, _ = sell("S")
    check(s_ev == [(k, k + 1, 1, 0) for k in range(8)] + [(8, 9, 1, 1), (9, 11, 1, 1), (11, 13, 2, 1)],
          "S: the t9 basket does not add at the 15-pip bounce (step 20) and closes ONE knee at t11 where the control closes two (%s)" % s_ev[8:])
    lt_ev, lt_pr = sell("LT")
    check([e[:3] for e in lt_ev] == [e[:3] for e in t_ev] and abs(lt_pr[8] - 2 * t_pr[8]) <= 0.021, "LT: T's path with twice its profit")
    for arm in ARMS:
        b_ = res[(arm, True)][0]["long"]
        bc = res[("control", True)][0]["long"]
        check(np.array_equal(b_["close"], bc["close"]) and np.array_equal(b_["profit"], bc["profit"]) and int(b_["kind"].sum()) == 0,
              "%s: the sinking buy side is untouched (per-side walk) and never boosted" % arm)
    st_c = trig_stats(tpk, res[("control", True)][0], info0)
    for arm in JUDGED:
        st_a = trig_stats(tpk, res[(arm, True)][0], res[(arm, True)][1])
        pf = proof(tpk, res[("control", True)][0], st_c, res[(arm, True)][0], st_a)
        check(pf["ok"] and st_a["first_boost_tick"] == 8, "proof %s: first boosted open t8 = the control's first would-boost open; %s" % (arm, pf["why"]))
    # the mirror: the sell side sinks, the buy side is boosted
    pxm = [2.0 - x for x in px]
    tpm = mk(pxm)
    rm = hs_run(tpm, geo, rws, flat, MODE["L"], KT)[0]
    check(rm["long"]["xc"]["boosted_opens"] >= 1 and rm["short"]["xc"]["boosted_opens"] == 0 and int(rm["long"]["kind"].sum()) >= 1,
          "mirror: the sell side sinks, the BUY side's new baskets are boosted (%s)" % rm["long"]["xc"])
    # K above any basket: every arm = control
    for arm in JUDGED:
        r9, _ = hs_run(tpk, geo, rws, flat, MODE[arm], 16)
        ok9, _w = R.identical(res[("control", True)][0], r9)
        check(ok9, "K = 16 (above the 15-knee cap): %s = control bit for bit" % arm)

    # 3. mode 0 = t653 on three more tapes: a walk with landed rows (re-pricing, closed windows), the gap ladder, the interleaved walk
    r_nt = {"at": np.array([2, 40, 150]), "ofo": np.array([1, 1, 1]), "step": np.array([12, 9, 10]), "take": np.array([8, 12, 10]),
            "mi": np.array([500, 1200, 2001]), "n_rows": 3, "trend_rows": 0, "vr_med": 1.0}
    walk = mk(list(1.0 + 0.004 * np.sin(np.arange(400) / 7.0) + 0.0007 * np.cos(np.arange(400) / 1.3) - 0.00002 * np.arange(400)), dt_ns=600 * 10 ** 9)
    gw = {s: geo_for(s, r_nt) for s in SIDES}
    gap = mk([1.0, 0.99, 0.98, 0.97, 0.985, 1.0, 1.01, 1.0, 0.99, 0.975, 0.96, 0.99, 1.02])
    for name, tpx, rr, fl_ in (("walk + rows + closed + ladder", walk, r_nt, dict(adaptive=1, adx=1, vol=1, closed=1, ladder=1)),
                               ("gap ladder", gap, no_rows, dict(adaptive=0, adx=0, vol=0, closed=0, ladder=1)),
                               ("interleaved", walk, r_nt, dict(adaptive=1, adx=1, vol=1, closed=1, ladder=1, shared=True, fallback=True))):
        gg = gw if rr is r_nt else geo
        rows2 = {s: rr for s in SIDES}
        a0 = T.pair_run(tpx, gg, rows2, fl_)
        b0, _ = hs_run(tpx, gg, rows2, fl_, 0, KT)
        ok, why = R.identical(a0, b0)
        lad = sum(b0[s]["ctr"]["ladders"] for s in SIDES)
        check(ok, "mode 0 = t653 bit for bit on the %s tape (%s; ladders built %d)" % (name, why, lad))
        if name == "gap ladder":
            check(lad > 0, "the gap tape exercises the op_stop ladder (%d)" % lad)
            bl, _ = hs_run(tpx, gg, rows2, fl_, MODE["L"], 1)
            check(any(int(bl[s]["kind"].sum()) > 0 for s in SIDES) and sum(bl[s]["ctr"]["ladders"] for s in SIDES) > 0,
                  "gap tape, K = 1: L boosts baskets and the ladder path still builds rungs (%d)" % sum(bl[s]["ctr"]["ladders"] for s in SIDES))

    # 3b. THE SCHEDULE KERNEL: control = t653, the 4 fixed arms = 1-stage schedules bit for bit, a 3-stage schedule by hand
    cache = {}
    for nbx in (True, False):
        sc0, inf0 = sc_run(tpk, geo, rws, flat, [], cfg, cache, use_numba=nbx)
        ok, why = R.identical(ref, sc0)
        check(ok, "schedule kernel, no stage = t653's own kernel (numba=%s; %s)" % (nbx, why))
        for arm in JUDGED:
            sa, _ = sc_run(tpk, geo, rws, flat, FIXED[arm], cfg, cache, use_numba=nbx)
            ok, why = same_runs(res[(arm, True)][0], sa)
            check(ok, "fixed arm %s = the 1-stage schedule (threshold 8) bit for bit, kind column included (numba=%s; %s)" % (arm, nbx, why))
    check(abs(depth_share(inf0, 8) - 5.0 / 14.0) < 1e-12 and abs(depth_share(inf0, 12) - 0.0) < 1e-12 and abs(depth_share(inf0, 6) - 7.0 / 14.0) < 1e-12,
          "depth clock by hand: buy depth >= 8 at the end of t7..t11 = 5 of 14 hours, >= 6 from t5 = 7 of 14, never 12 (%.4f %.4f)" % (
              depth_share(inf0, 8), depth_share(inf0, 6)))
    three = [{"thr": 6, "lot": 1.5, "mult": 1.0, "take": 1.0, "step": 1.0}, {"thr": 8, "lot": 2.0, "mult": 1.0, "take": 1.0, "step": 1.0},
             {"thr": 10, "lot": 3.0, "mult": 1.0, "take": 1.0, "step": 1.0}]
    r3, i3 = sc_run(tpk, geo, rws, flat, three, cfg, cache)
    k3 = list(zip(r3["short"]["open"].tolist(), r3["short"]["kind"].tolist()))
    check(k3 == [(k, 0) for k in range(6)] + [(6, 1), (7, 1), (8, 2), (9, 2), (11, 3)] and r3["short"]["xs"][:3] == [2, 2, 1],
          "3-stage schedule by hand: sell opens at t6 / t7 see buy depth 6 / 7 (stage 1), t8 / t9 see 8 / 9 (stage 2), t11 sees 10 (stage 3) (%s)" % k3[5:])
    pr3, pc = r3["short"]["profit"], res[("control", True)][0]["short"]["profit"]
    check(abs(pr3[6] - 2.0 * pc[6]) <= 0.021 and abs(pr3[8] - 2.0 * pc[8]) <= 0.021 and abs(pr3[10] - 3.0 * pc[10]) <= 0.05,
          "3-stage: the stage lots 1.5 x 0.01 = 0.015 -> 0.02 (half away, the 0.01 step), 2 x -> 0.02, 3 x -> 0.03 scale the booked profit (%s vs control %s)" % ([round(x, 2) for x in pr3[6:]], [round(x, 2) for x in pc[6:]]))
    sh3 = stage_share(i3, three)
    check(abs(sh3[0] - 2.0 / 14) < 1e-12 and abs(sh3[1] - 2.0 / 14) < 1e-12 and abs(sh3[2] - 3.0 / 14) < 1e-12,
          "stage side-time shares by hand: depth 6-7 two hours, 8-9 two hours, >= 10 three hours of 14 (%s)" % ["%.4f" % x for x in sh3])
    r31, _ = sc_run(tpk, geo, rws, flat, three[:1], cfg, cache)
    check(not np.array_equal(r31["short"]["profit"], r3["short"]["profit"]) and r31["short"]["kind"].max() == 1,
          "the 3-stage schedule differs from the same schedule cut to stage 1")
    g0 = geo["long"]
    _sx, _tx, lmx, l0m = sched_tables(cfg, "long", g0, *g0["sets"], {"thr": 6, "lot": 1.0, "mult": 1.5, "take": 0.5, "step": 0.75}, {})
    check(list(lmx[2001][:4]) == [0.01, 0.03, 0.03, 0.03] and l0m == 0.01 and _tx[10, 1] == 5 and _sx[10, 2] == 8,
          "stage tables: mult 1.5 on factor 2 -> 3 (cap 3 x base), take 0.5 x 10 = 5, step 0.75 x 10 = 7.5 -> 8 (half away)")
    cs = candidates()
    check(len(cs) == N_CAND and cs == candidates() and all(1 <= len(c["stages"]) <= 3 for c in cs)
          and all([st["thr"] for st in c["stages"]] == sorted(set(st["thr"] for st in c["stages"])) for c in cs)
          and all(any(st[q] != 1.0 for q in KNOBS) for c in cs for st in c["stages"]) and any(len(c["stages"]) == 3 for c in cs),
          "candidates: 48, reproducible with seed 660, 1-3 stages, strictly increasing thresholds, no all-ones stage, a 3-stage one present")
    check(family({"stages": [{"lot": 3.0, "mult": 0.8, "take": 0.5, "step": 1.0, "thr": 8}]}) == "lot_up"
          and family({"stages": [{"lot": 1.5, "mult": 1.0, "take": 0.5, "step": 1.0, "thr": 8}]}) == "take_down"
          and family({"stages": [{"lot": 1.0, "mult": 1.0, "take": 1.0, "step": 2.0, "thr": 8}, {"lot": 1.0, "mult": 1.0, "take": 1.0, "step": 0.75, "thr": 12}]}) == "step_up",
          "families: the dominant knob by the summed log factor and its sign")
    # ranking: a perfect transfer is allowed, a reversed one forbidden; top vs random medians on a constructed search
    ids = [c["id"] for c in cs]
    def fake_s(f_e, f_m):
        Sx = {}
        for sym in LIVE:
            for era, fn in (("early", f_e), ("mid", f_m)):
                Sx[(sym, era)] = {"valid": True, "control": {"money": {"yearly": 0.1}},
                                  "cands": {i: {"money": {"yearly": 0.1 + fn(j)}} for j, i in enumerate(ids)}}
        return Sx
    rk = ranking(fake_s(lambda j: 0.01 * j, lambda j: 0.01 * j + 0.001), cs)
    check(all(r["allowed"] for r in rk.values()) and all(r["early->mid"]["top_med"] > r["early->mid"]["rnd_med"] for r in rk.values()),
          "ranking: a transferring order is allowed in both directions and its top half beats the random half")
    rk2 = ranking(fake_s(lambda j: 0.01 * j, lambda j: -0.01 * j), cs)
    check(not any(r["allowed"] for r in rk2.values()) and all(r["early->mid"]["top_med"] < r["early->mid"]["rnd_med"] for r in rk2.values()),
          "ranking: a reversed order is forbidden and its top half loses to the random half")

    # 4. words (t640's verdict code) and scoring
    p = {"income": 100.0, "floor": 100.0, "yearly": 1.0}
    check(R.word(p, {"income": 101.0, "floor": 100.0, "yearly": 1.01}) == "tie" and R.word(p, {"income": 110.0, "floor": 100.0, "yearly": 1.1}) == "won"
          and R.word(p, {"income": 90.0, "floor": 100.0, "yearly": 0.9}) == "lost", "words: tie band 0.02 x the control yearly")

    def fake(wd, share):
        cm = {"income": 100.0, "floor": 100.0, "yearly": 0.25}
        arms_ = {"control": {"money": cm, "trig": {"union_share": share}}}
        for arm in JUDGED:
            arms_[arm] = {"money": cm, "word": wd[arm], "half": "income"}
        return {"valid": True, "arms": arms_}
    Cf = {(s, e): fake({"L": "won", "T": "lost", "S": "tie", "LT": "won"}, 0.05) for s in LIVE for e in ERAS}
    Pf = {e: {"control": {"floor": 100.0}, "L": {"floor": 90.0}} for e in ERAS}
    Jf = {(a, e): {"verdict": "НИЧЕГО"} for a in JUDGED for e in ERAS}
    sc_ = dict((a, s) for a, s, _ in score(Cf, Jf, Pf))
    check(sc_ == {"H1": "HIT", "H2": "HIT", "H3": "HIT", "H4": "HIT", "H5": "HIT"}, "score: all five hit on a constructed result (%s)" % sc_)
    Cf2 = {(s, e): fake({"L": "lost", "T": "won", "S": "won", "LT": "won"}, 0.30) for s in LIVE for e in ERAS}
    Pf2 = {e: {"control": {"floor": 100.0}, "L": {"floor": 110.0}} for e in ERAS}
    Jf2 = dict(Jf)
    Jf2[("L", "mid")] = {"verdict": "ЗАКОН ПО ЗНАКУ (величина сосредоточена)"}
    sc2 = dict((a, s) for a, s, _ in score(Cf2, Jf2, Pf2))
    check(sc2 == {"H1": "MISS", "H2": "MISS", "H3": "MISS", "H4": "MISS", "H5": "MISS"}, "score: all five miss on the reverse (%s)" % sc2)
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


def worst_check(sym: str, era: str, views, log=print) -> dict:
    """WHERE THE FLOOR IS SET: the control's worst combined hour (the piggy floor's binding hour is the minimum of the summed floating,
    t508 measure 'worst_at'), each side's floating and open-basket state at that hour's last tick, and whether the H1 row landed then is
    ADX-trending (no first order on either side). Answers why a healthy-side lever can leave the floor unchanged to the cent."""
    import t508_floor_levers as F
    src, tp, real = load_inputs(sym, era, views, log)
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rowsd, geod = {}, {}
    for side in SIDES:
        rowsd[side] = T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True)
        geod[side] = T.side_geo(tp, src["cfg"], side, rowsd[side])
    runs = T.pair_run(tp, geod, rowsd, fl2)
    leg = T.toy_leg(tp, runs)
    m = F.measure(leg)
    ep = tp["hour_s"]
    h = int(np.nonzero(ep == int(m["worst_at"]))[0][0]) if m.get("worst_at") is not None else int(np.argmin(sum(np.round(r["fl"], 2) for r in runs.values())))
    last = int(np.nonzero(tp["hid"] == h)[0][-1])
    out = {"sym": sym, "era": era, "worst_at": R._ts(int(ep[h]) * 10 ** 9), "floor": m["floor"], "worst": m["worst"], "sides": {}}
    for s_ in SIDES:
        r = runs[s_]
        o, c = r["open"], r["close"]
        live = bool(np.any((o <= last) & (c > last))) or (int(r["ctr"]["opens"]) > o.size and (o.size == 0 or last >= int(c[-1])))
        lv = None
        k = np.nonzero((o <= last) & (c > last))[0]
        if k.size:
            lv = int(r["levels"][k[0]])
        out["sides"][s_] = {"floating": float(np.round(r["fl"][h], 2)), "open_basket": live, "levels_at_close": lv}
    ra = rowsd["long"]["at"]
    j = int(np.searchsorted(ra, last, side="right")) - 1
    out["trending"] = bool(j >= 0 and rowsd["long"]["ofo"][j] == 0)
    hs = [s_ for s_ in SIDES if out["sides"][s_]["floating"] >= 0.0 or not out["sides"][s_]["open_basket"]]
    out["healthy_flat"] = any(not out["sides"][s_]["open_basket"] for s_ in SIDES)
    log("[t660w] %s %s worst hour %s floor %.0f: sell floating %.2f (open %s) buy floating %.2f (open %s); ADX trending row: %s" % (
        sym, era, out["worst_at"], m["floor"], out["sides"]["short"]["floating"], out["sides"]["short"]["open_basket"],
        out["sides"]["long"]["floating"], out["sides"]["long"]["open_basket"], out["trending"]))
    os.makedirs(CACHE, exist_ok=True)
    with io.open(os.path.join(CACHE, "worst_%s_%s.json" % (sym, era)), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    del tp, runs, hs
    return out


def worst_lines(C: dict) -> list:
    """The floor-setting hour per leg-era and how many arms / candidates left the floor unchanged to the cent."""
    L = ["WHERE THE FLOOR IS SET (control; the piggy floor's binding hour = the worst summed floating hour; per side the floating at that hour's",
         "last tick and whether a basket was open; ADX = the landed H1 row is trending, i.e. NO first order on either side; same floor = arms of",
         "the 4 whose floor equals the control's to the cent)",
         "leg     era   | worst hour          |   floor | sell floating open | buy floating open | ADX trend | same floor L T S LT"]
    for (sym, era), c in sorted(C.items(), key=_key):
        p = os.path.join(CACHE, "worst_%s_%s.json" % (sym, era))
        if not os.path.exists(p):
            continue
        with io.open(p, encoding="utf-8") as f:
            w = json.load(f)
        same = " ".join("=" if abs(c["arms"][a]["money"]["floor"] - c["arms"]["control"]["money"]["floor"]) < 0.005 else "." for a in JUDGED)
        A = w["sides"]
        L.append("%-7s %-5s | %-19s | %7.0f | %13.2f %-4s | %12.2f %-4s | %-9s | %s" % (
            sym, era, w["worst_at"], w["floor"], A["short"]["floating"], "yes" if A["short"]["open_basket"] else "no",
            A["long"]["floating"], "yes" if A["long"]["open_basket"] else "no", "yes" if w["trending"] else "no", same))
    return L


def write_candidates(cands: list) -> None:
    """The candidate list on disk with the time it was generated (by date), before any run reads it; never rewritten if equal."""
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, "candidates.json")
    if os.path.exists(p):
        with io.open(p, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("cands") == cands:
            return
    with io.open(p, "w", encoding="utf-8") as f:
        json.dump({"generated": R._stamp(), "seed": SEED, "rule": SCHED_RULE, "cands": cands}, f, ensure_ascii=False, indent=1)


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: %s %s" % MINI)
    ap.add_argument("--run", action="store_true", help="run the cells (--symbols, --eras) into logs/t660/")
    ap.add_argument("--report", action="store_true", help="render the cached cells")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--skip-done", action="store_true", help="--run: skip cells already in logs/t660/")
    ap.add_argument("--write")
    ap.add_argument("--worst", action="store_true", help="the control's floor-setting hour per leg-era (--symbols, --eras) into logs/t660/")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    cands = candidates()
    write_candidates(cands)
    if a.mini:
        import t629_side_burden as B
        views = B.load((MINI[0],), log=lambda *x: None) if MINI[1] == "ours" else None
        pre = load_inputs(MINI[0], MINI[1], views)
        cell(MINI[0], MINI[1], views, pre=pre)
        mc = mini_cands(cands)
        sched_cell(MINI[0], MINI[1], views, mc, tag="_mini", pre=pre)
        del pre
        KEEP.clear()
        C = load_cells((MINI[0],), (MINI[1],))
        print("\n".join(mini_lines(C.get(MINI))))
        print("\n".join(sched_mini_lines(load_sched((MINI[0],), (MINI[1],), tag="_mini"), mc)))
        return 0
    syms = tuple(a.symbols.split(",")) if a.symbols else LIVE
    eras = tuple(a.eras.split(",")) if a.eras else ERAS
    if a.worst:
        import t629_side_burden as B
        views = B.load(tuple(syms), log=lambda *x: None) if "ours" in eras else None
        for era in eras:
            for sym in syms:
                worst_check(sym, era, views)
        return 0
    if a.run:
        import t629_side_burden as B
        views = B.load(tuple(syms), log=lambda *x: None) if "ours" in eras else None
        for era in eras:
            for sym in syms:
                d1 = os.path.exists(os.path.join(CACHE, "cell_%s_%s.json" % (sym, era)))
                d2 = os.path.exists(os.path.join(CACHE, "sched_%s_%s.json" % (sym, era)))
                if a.skip_done and d1 and d2:
                    print("[t660] %s %s cached - skipped" % (sym, era), flush=True)
                    continue
                pre = load_inputs(sym, era, views)
                if not (a.skip_done and d1):
                    cell(sym, era, views, pre=pre)
                if not (a.skip_done and d2):
                    sched_cell(sym, era, views, cands, pre=pre)
                del pre
                KEEP.clear()
        return 0
    if a.report:
        C = load_cells(syms, eras)
        rp = os.path.join(CACHE, "reading.txt")
        if os.path.exists(rp):
            with io.open(rp, encoding="utf-8") as f:
                READING_EXTRA[:] = [x.rstrip("\n") for x in f if x.strip()]
        txt = render(C, mini=MINI if MINI in C else None, stamp=R._stamp())
        S = load_sched(syms, eras)
        if S:
            Sm = load_sched((MINI[0],), (MINI[1],), tag="_mini")
            extra = []
            if Sm:
                extra = ["", "B0. THE JUDGED MINI-RUN OF THE SEARCH (run first, %s %s, 4 candidates incl. a 3-stage one and its stage-1 cut)" % MINI]
                extra += ["  " + x for x in sched_mini_lines(Sm, mini_cands(cands))]
            sl = sched_lines(S, cands)
            txt = txt + "\n".join(sl[:4] + extra + sl[4:]) + "\n"
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt)
            print("[t660] wrote %s" % a.write)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
