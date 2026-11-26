"""Event-driven interleaved driver (task #8, 2026-07-10) - the fast twin of
tick_core.run_interleaved().

DESIGN: fast = slow on a sparse SUPERSET of its action ticks. The driver
never re-implements any trading semantics: at every tick it decides to
visit, it runs the exact same per-tick body the slow lockstep driver runs -
acct.tick_prelude(i) (копилка sweep -> minute stop-out -> account guards,
shared code via _make_interleaved_account) followed by short._step_tick(i)
then long._step_tick(i). Correctness therefore reduces to ONE claim: the
visited set contains every tick where the slow driver's body would either
take an action or mutate state that a later tick can observe. Visiting any
EXTRA tick is always safe - the slow driver runs the same body on every
tick, and the body is a no-op on no-action ticks by construction.

The visited set is the union of:
- both sides' first TP crossings and first add-distance crossings (the
  fast single-side engine's chunk-extreme searches, tick_core_fast);
  a gate-blocked add candidate re-searches from the next tick, so the
  _can_add_level cooldown side effects happen tick-for-tick like slow;
- ct-timer deadline ticks per side (plus per-tick stretches while a side's
  ct state is "fire on next no-action tick": _ct_first_tick_pending or a
  None reset - slow fires those on the very next no-action tick);
- schedule-row landing ticks (every row with at least one tick under it
  must be applied - bridge_replay lands on rows, ScheduleCursor jumps the
  rest) and daily-close boundary crossings per side;
- the first tick of every minute while stop-out modeling is on (the tester
  checks the margin level ONLY there - see run_interleaved's decoding);
- account-guard threshold crossings: for a FIXED pair of baskets the
  combined floating F(t) = a_bid*bid[t] + a_ask*ask[t] + const is affine
  in the tick prices, so every enabled guard threshold (close-all by
  profit/drawdown, bite region entry, StopTrade hysteresis latch/unlatch
  boundaries) is a price-level crossing, located with the same chunked
  prefilter as TP crossings. The search runs in the affine form while the
  prelude re-evaluates the exact per-order form at the visited tick, so
  the search is padded by _GUARD_EPS dollars: false positives only add a
  harmless visit, false negatives are impossible;
- EVERY tick while a side is flat and openable, or while any pending-stop/
  fuse machinery is live: there the EA evaluates gates (and trips shared
  cooldown timers) per tick, which cannot be skipped. Flat stretches are
  still hopped over when provably inert: the whole minute when the pure
  time gates say no (minute cache granularity), the close-pause window,
  an armed spread-cooldown window, a kill-switch row, past FinalGridDate.

Requires VectorizedTickGridEngine instances (for the FloatingSegments
recording hooks and _daily_close_idx) and delay 0/0 + one shared GateTimers,
like run_interleaved. Floating P&L is recorded as analytic segments exactly
like the single-side fast engine; margin/cycle bookkeeping happens inside
the shared per-tick body, so it matches the slow driver by construction.

Must be cross-validated bit-exactly against run_interleaved before being
trusted - see tests/test_tick_core_fast_interleaved.py and the community-set
A/B (verify_sets_batch)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import gating, tiers
from .orders import GridCycleResult
from .tick_core import (
    _PRELUDE_SKIP,
    _PRELUDE_STOP,
    TickGridEngine,
    _in_run_sweep,
    _make_interleaved_account,
    AccountGuards,
    share_prepared_arrays,
)
from .tick_core_fast import (
    _CHUNK,
    VectorizedTickGridEngine,
    _first_add_cross,
    _first_tp_cross,
)
from .floating_segments import FloatingSegments

# Padding (USD) for the affine guard-threshold searches: must exceed the
# float discrepancy between the vectorized affine form and the prelude's
# per-order summation (~1e-7 USD at 20 XAUUSD-sized legs), and stay far
# below any meaningful guard threshold granularity (dollars).
_GUARD_EPS = 1e-3


def _first_affine_cross(bids, asks, cb_max, cb_min, ca_max, ca_min,
                        a_bid, a_ask, const, thr, up, start, end):
    """First tick in [start, end) where F = a_bid*bid + a_ask*ask + const
    crosses thr (F >= thr - eps when up, F <= thr + eps when down), or end.

    a_bid >= 0 (long side's lot mass) and a_ask <= 0 (short side's), so the
    per-chunk bound of F's max is a_bid*bid_max + a_ask*ask_min + const and
    of its min a_bid*bid_min + a_ask*ask_max + const - fl(x*y) and fl(x+y)
    are monotone, so the bound holds in float arithmetic too. Partial
    chunks can false-positive exactly like _first_tp_cross."""
    if start >= end:
        return end
    c0 = start // _CHUNK
    c1 = (end - 1) // _CHUNK
    if up:
        bound = a_bid * cb_max[c0:c1 + 1] + a_ask * ca_min[c0:c1 + 1] + const
        cand = np.flatnonzero(bound >= thr - _GUARD_EPS)
    else:
        bound = a_bid * cb_min[c0:c1 + 1] + a_ask * ca_max[c0:c1 + 1] + const
        cand = np.flatnonzero(bound <= thr + _GUARD_EPS)
    for rc in cand:
        c = c0 + int(rc)
        lo = max(start, c * _CHUNK)
        hi = min(end, (c + 1) * _CHUNK)
        f = a_bid * bids[lo:hi] + a_ask * asks[lo:hi] + const
        idx = np.flatnonzero(f >= thr - _GUARD_EPS) if up else np.flatnonzero(f <= thr + _GUARD_EPS)
        if idx.size:
            return lo + int(idx[0])
    return end


class _SideWalk:
    """Per-side candidate state: cached first-crossing indices, invalidated
    whenever the account epoch changes (any basket/settings/ct mutation on
    EITHER side - cross-side coupling via the margin gate and balance-scaled
    lots means one side's mutation can move the other side's candidates
    only through gate OUTCOMES, which are re-evaluated at visited ticks;
    the crossing POSITIONS depend solely on this side's basket/settings,
    but one shared epoch key keeps the invalidation reasoning trivial)."""

    __slots__ = ("eng", "close_prices", "close_ext", "open_prices", "open_ext",
                 "sched_visits", "sched_ptr", "tp_cand", "add_cand", "add_memo",
                 "ct_td", "ct_td_timing", "ct_cache", "seen_epoch", "final_idx",
                 "bids", "asks", "cb_max", "cb_min", "ca_max", "ca_min",
                 "pend_cand", "pend_seen_epoch", "decay_cache",
                 "age_tier_cache",
                 "money_cand", "money_day", "tp_day")

    def __init__(self, eng, bids, asks, cb_max, cb_min, ca_max, ca_min):
        self.eng = eng
        # raw arrays + all four extremes for the pending-mode skip (rung
        # fills and fuse-SL touches run against the opposite direction of
        # this side's usual close/open pair)
        self.bids, self.asks = bids, asks
        self.cb_max, self.cb_min = cb_max, cb_min
        self.ca_max, self.ca_min = ca_max, ca_min
        self.pend_cand = -1
        self.pend_seen_epoch = None
        if eng.is_buy:
            self.close_prices, self.close_ext = bids, cb_max
            self.open_prices, self.open_ext = asks, ca_min
        else:
            self.close_prices, self.close_ext = asks, ca_min
            self.open_prices, self.open_ext = bids, cb_max
        arr = eng._rt_schedule_idx_per_tick
        if arr is None:
            self.sched_visits = np.empty(0, dtype=np.int64)
        else:
            # every tick where the row IN FORCE changes must be visited so
            # _step_tick applies it exactly when the slow driver would (the
            # array is already shifted one tick per post_tick_handler
            # semantics - see _prepare_run)
            self.sched_visits = np.flatnonzero(arr[1:] != arr[:-1]) + 1
        self.sched_ptr = 0
        self.tp_cand = -1
        self.tp_day = None          # T-415: день, на который посчитан tp_cand
        self.add_cand = -1
        self.add_memo = [-1, None]
        self.ct_td = None
        self.ct_td_timing = None
        self.ct_cache = (None, 0)  # (reset_ns the index was computed for, index)
        # T-134: (open_time_ns дедлайн считался для, индекс дедлайна) -
        # дедлайн двигается только с open_time первого колена (новая корзина)
        self.decay_cache = (None, 0)
        # T-613 stage A: the conditional tier gate's deadline cache, the same shape.
        self.age_tier_cache = (None, 0)
        # T-151: money-close crossing candidate + the calendar day it was
        # computed for (midnight moves the trigger via swap, so a day change
        # invalidates the candidate even with the epoch unchanged)
        self.money_cand = -1
        self.money_day = None
        self.seen_epoch = None
        # FinalGridDate как ИНДЕКС (только при статичных настройках - с
        # расписанием дату может сменить строка): первый тик с
        # times[i] >= final; i >= final_idx эквивалентен «не within» -
        # заменяет датовое np-сравнение на int-сравнение в пер-тиковом
        # плоском скане (~10% плотного прогона, py-spy 2026-07-10)
        fst = eng.settings.final_stop_trading
        if eng.schedule is None and fst is not None:
            self.final_idx = int(eng._rt_times.searchsorted(np.datetime64(fst)))
        else:
            self.final_idx = None

    def next_sched_visit(self, i: int, n: int) -> int:
        arr = self.sched_visits
        ptr = self.sched_ptr
        while ptr < len(arr) and arr[ptr] < i:
            ptr += 1
        self.sched_ptr = ptr
        return int(arr[ptr]) if ptr < len(arr) else n

    def _flat_candidate(self, i: int, n: int, times, keys) -> int:
        """Next tick a FLAT side needs visiting. Per-tick (returns i) when
        the open gate chain could reach the mutating spread/vol gates or
        actually open; hops over provably inert stretches - see module
        docstring. Every hop target is exactly the first tick where the
        skipped condition can change."""
        eng = self.eng
        s = eng.settings
        sched_next = self.next_sched_visit(i, n)
        # is_can_open_order short-circuits at these before ANY side effect:
        # a kill-switch row / permanent block can only end at a row change
        if not s.open_positions or not s.open_first_order or eng._is_block_work:
            return sched_next
        if self.final_idx is not None and i >= self.final_idx:
            # FinalGridDate passed with static settings: no first order can
            # ever open again on this side (same hop as the fast single-side
            # engine's flat branch); int-compare vs the precomputed index ==
            # `not is_within_final_grid_date(s, times[i])` by construction
            return n
        t = times[i]
        # pure time-part of the gate (minute/bar granularity, no side
        # effects): a False minute is inert - hop to the next minute
        if not eng._first_order_time_gates(t):
            nxt = keys.next_minute_idx(i)
            return min(max(nxt, i + 1), sched_next)
        # pause-after-close window: pure time comparison, deadline known
        if not gating.is_close_pause_elapsed(s, eng._last_close_time, t):
            # EA integer-second semantics: first proceeding tick is the first
            # one at/after trunc_to_second(close_time) + pause (see
            # gating._whole_seconds) - anchoring at the raw ms close time
            # would hop PAST ticks the fixed gate already lets through
            close_sec = eng._last_close_time.astype("datetime64[s]").astype("datetime64[ns]")
            deadline = close_sec + np.timedelta64(int(s.pause_on_close_in_sec), "s")
            nxt = int(np.searchsorted(times, deadline, side="left"))
            return min(max(nxt, i + 1), sched_next)
        if not gating.is_leverage_valid(s, eng.account_leverage):
            # static comparison - can only change with a schedule row
            return sched_next
        # armed spread cooldown: blocked with NO side effects until expiry
        # (the gate returns False before re-arming while the timer runs)
        gates = eng._gates
        if s.max_spread != 0 and gates.spread_until is not None and t < gates.spread_until:
            nxt = int(np.searchsorted(times, gates.spread_until, side="left"))
            return min(max(nxt, i + 1), sched_next)
        # vol cooldown alone is only skippable when the spread gate cannot
        # trip its own timer first (it is evaluated BEFORE vol every tick)
        if (s.vol_candle_max_size != 0 and s.max_spread == 0
                and gates.vol_until is not None and t < gates.vol_until):
            nxt = int(np.searchsorted(times, gates.vol_until, side="left"))
            return min(max(nxt, i + 1), sched_next)
        return i

    def candidate(self, i: int, n: int, times, keys, epoch) -> int:
        eng = self.eng
        if eng._pending_machinery_live():
            # op_stop sparse-skip (2026-08-02): a live ladder used to force
            # the whole driver per-tick for its lifetime. The engine-side
            # candidate bounds every observable pending-step condition; a
            # per-consumer epoch slot (NOT seen_epoch - see the staleness
            # comment below) caches it, and any state change that could
            # move it bumps _basket_ver, i.e. the epoch. A ct fire without
            # a toggle moves only the deadline - and that fire tick IS the
            # cached candidate, so the next call's `pend_cand < i` refresh
            # picks up the new deadline. Skip-disallowed states return i
            # (per-tick, the pre-fix behavior). The driver replays the
            # skipped stretch's bracket refresh before stepping (see
            # _pending_replay_brackets in run_interleaved_fast).
            if epoch != self.pend_seen_epoch or self.pend_cand < i:
                self.pend_seen_epoch = epoch
                self.pend_cand = eng._pending_skip_candidate(
                    times, self.bids, self.asks, i, n,
                    self.cb_max, self.cb_min, self.ca_max, self.ca_min)
            return min(self.pend_cand, self.next_sched_visit(i, n))
        if not eng.orders:
            return self._flat_candidate(i, n, times, keys)
        if eng._tp_invalid_stage:
            # T-523 (R2): the "Invalid stops" fallback of _settle_after_mutation is
            # a COUNTDOWN of calls - _tp_and_hit runs it down once per visited
            # tick (armed -> detected -> the forced close), so every tick of it
            # has to be visited, exactly as the slow driver does. Nothing below
            # lands on those ticks (no price crossing is due), the countdown
            # was decremented only when some other candidate happened to visit,
            # and the forced close came late (00:03:00 against 00:02:30, -15.6
            # against -11.6 on the test scene). The pending-mode branch above
            # gets this from _pending_skip_candidate; the single-side walk
            # never arms the fallback at all (ENGINE_PARITY, T-501). Before
            # `seen_epoch` on purpose: an early return must not consume the
            # change flag of the caches below (see the comment under here).
            return i
        # staleness is tracked PER CONSUMER, not by a one-shot driver flag:
        # when another consumer's candidate short-circuits an iteration to
        # e == i, this walk isn't consulted at all and a one-shot flag would
        # be consumed before it ever saw the change (the missed-add bug of
        # the first cut, 2026-07-10). Marked seen only HERE, so the caches
        # are refreshed on the first orders-branch call after any change
        # (the flat/pending early returns never touch them).
        epoch_changed = epoch != self.seen_epoch
        self.seen_epoch = epoch

        # --- side has an open basket: event-driven crossings ---
        # T-415: со взведённым рычагом линия безубытка едет в каждую полночь,
        # поэтому кандидат тейка обязан пересчитываться и на смене
        # КАЛЕНДАРНОГО ДНЯ, а не только на смене эпохи - ровно как money_cand
        # ниже. Эпоха бьётся через _basket_ver внутри _update_tp_swap, но
        # доедет она только на ПОСЕЩЁННОМ тике, а день-ключ гарантирует, что
        # такой тик будет.
        tp_day = None
        if eng.orders and eng._noloss_swap_on() and eng.swap_settings is not None:
            eng._update_tp_swap(times[i])
            tp_day = int(times[i].astype("datetime64[D]").astype("int64"))
        if epoch_changed or self.tp_cand < i or (
                tp_day is not None and tp_day != self.tp_day):
            self.tp_day = tp_day
            tp = eng._tp_price(self.close_prices[i])
            self.tp_cand = _first_tp_cross(
                self.close_prices, self.close_ext, i, n, tp, eng.is_buy)
            if tp_day is not None:
                d_end = int(np.searchsorted(
                    times,
                    np.datetime64(tp_day + 1, "D").astype("datetime64[ns]"),
                    side="left"))
                if d_end < self.tp_cand:
                    self.tp_cand = d_end
        cand = self.tp_cand

        # a kill-switch row (open_positions off) or a permanent block makes
        # _can_add_level return False at its FIRST check - no cooldown side
        # effects, so those blocked candidates need no visits at all (the
        # ct deadlines below still get theirs); _block_work_by_stop_trade
        # is per-tick state and cannot justify skipping
        if (eng.settings.open_positions and not eng._is_block_work
                and len(eng.orders) < eng.settings.max_open_orders):
            if epoch_changed or self.add_cand < i:
                if epoch_changed:
                    self.add_memo = [-1, None]
                # T-351: identities while the partial exit is off - the same
                # two lines as in the reference loop and the single-side walk
                last_price = eng._partial_exit_anchor(eng.orders[-1].open_price)
                step = eng._add_step(eng._pips_to_price(
                    tiers.grid_step_pips(
                        eng.settings,
                        eng._partial_exit_level(len(eng.orders) + 1))))
                self.add_cand = _first_add_cross(
                    self.open_prices, self.open_ext, i, n,
                    last_price, step, eng.is_buy, self.add_memo)
            if self.add_cand < cand:
                cand = self.add_cand

        # ct deadline: slow fires _maybe_apply_ct_timer on every no-action
        # tick; it only DOES anything at deadlines / the once-per-run first
        # tick / a None-reset init - those ticks must be visited (per-tick
        # while the state is "fires on next no-action tick")
        timing = eng.settings.take_profit_control_timing
        if timing != 0:
            if eng._ct_first_tick_pending or eng._ct_last_reset_time is None:
                return min(cand, i)
            if self.ct_td_timing != timing:
                self.ct_td = np.timedelta64(int(timing), "s")
                self.ct_td_timing = timing
                self.ct_cache = (None, 0)
            # the deadline index only moves when the reset anchor does (at
            # visited mutation/fire ticks) - a per-iteration searchsorted
            # here was pure overhead on per-tick stretches (xau.set outlier)
            reset_ns = eng._ct_last_reset_ns
            if self.ct_cache[0] != reset_ns:
                # EA whole-second anchoring, same as tick_core_fast's walk
                ct_reset_sec = eng._ct_last_reset_time.astype("datetime64[s]").astype("datetime64[ns]")
                self.ct_cache = (reset_ns, int(np.searchsorted(
                    times, ct_reset_sec + self.ct_td, side="left")))
            ct = self.ct_cache[1]
            if ct < i:
                ct = i  # overdue (deadline passed during an action tick) -
                # slow fires on the first no-action tick it reaches
            if ct < cand:
                cand = ct

        # T-134 decay deadline: _step_tick's _update_decay flips the flag
        # only on a VISITED tick, so the deadline must be a candidate or a
        # skip lands past it and the take decays late (slow visits every
        # tick). Cached on the first knee's open_time - the only thing that
        # moves the deadline (settings are static per run).
        dl = eng._decay_deadline()
        if dl is not None and not eng._decay_active:
            key = eng._time_ns(eng.orders[0].open_time)
            if self.decay_cache[0] != key:
                self.decay_cache = (key, int(np.searchsorted(times, dl,
                                                             side="left")))
            d = self.decay_cache[1]
            if d < i:
                d = i  # overdue (deadline passed during an action tick)
            if d < cand:
                cand = d

        # T-613 stage A deadline: the same candidate bound for the conditional
        # tier gate (the flag flips only on a visited tick).
        adl = eng._age_tier_deadline()
        if adl is not None and not eng._age_tier_active:
            akey = eng._time_ns(eng.orders[0].open_time)
            if self.age_tier_cache[0] != akey:
                self.age_tier_cache = (akey, int(np.searchsorted(times, adl,
                                                                 side="left")))
            a = self.age_tier_cache[1]
            if a < i:
                a = i
            if a < cand:
                cand = a

        # T-151 money-close trigger: a close-side price level like the TP
        # cross. NOTE _daily_close_idx below is NOT an unconditional daily
        # visit (it returns n when CloseAllOrders_EveryDay is off), so the
        # day-boundary visit the swap-moved trigger needs is added here.
        thr = eng._money_close_trigger(times[i])
        if thr is not None:
            # T-242: a NEGATIVE threshold is a money STOP - the close-side
            # array is the same, the comparison direction and its chunk
            # extreme flip (this walk already holds all four). For X > 0
            # m_dir == eng.is_buy and m_ext IS self.close_ext.
            m_dir = eng._money_close_dir_buy()
            if eng.is_buy:
                m_ext = self.cb_max if m_dir else self.cb_min
            else:
                m_ext = self.ca_max if m_dir else self.ca_min
            day_i = int(times[i].astype("datetime64[D]").astype("int64"))
            if epoch_changed or self.money_cand < i or day_i != self.money_day:
                self.money_day = day_i
                m = _first_tp_cross(self.close_prices, m_ext, i, n,
                                    thr, m_dir)
                if eng.swap_settings is not None:
                    d_end = int(np.searchsorted(
                        times,
                        np.datetime64(day_i + 1, "D").astype("datetime64[ns]"),
                        side="left"))
                    if d_end < m:
                        m = d_end
                self.money_cand = m
            if self.money_cand < cand:
                cand = self.money_cand

        # T-351: the partial exit is a TICK predicate and the drain itself
        # lives in the shared _step_tick, which this driver runs on VISITED
        # ticks only - so the tick it must fire on has to be a candidate or
        # the alternating run would trade a rule the reference run does not.
        # _pe_candidate returns i when the predicate is already true (a fill
        # at the previous visited tick, or a drain the trade break refused)
        # and the age deadline otherwise.
        pe = eng._pe_candidate(times, i, n)
        if pe < cand:
            cand = pe

        # T-514: the risk-off FLATTEN is a tick predicate of the same kind - a
        # STATE (gate on AND book heavy), acted on in the shared _step_tick,
        # which this driver runs on visited ticks only. The tick it must fire
        # on has to be a candidate or the alternating run would trade a rule
        # the reference run does not. (The drain, mode H, is already in pe:
        # _pe_candidate asks for both.) _riskoff_candidate returns i when the
        # side is armed now - a fill at the previous visited tick, or a flatten
        # the trade break refused, retried per tick - and otherwise the first
        # tick of the next gate window on a heavy book. Not cached: it is one
        # attribute test for a side that is off (inline - this runs once per
        # visited tick), and a bisect plus one sum over the knees for a side
        # that is on - and a stale answer here would be a missed reaction, the
        # one failure this driver cannot afford.
        if eng.settings.riskoff_book_lots > 0.0:
            rf = eng._riskoff_candidate(times, i, n, False)
            if rf < cand:
                cand = rf

        daily = eng._daily_close_idx(times, i - 1 if i else 0, n)
        if daily < cand:
            cand = daily
        sched = self.next_sched_visit(i, n)
        if sched < cand:
            cand = sched
        return cand


class _GuardWalk:
    """Account-guard crossing searches for one epoch: recomputes the affine
    F(t) coefficients from both baskets and locates the first tick where any
    ENABLED guard condition can change the account state. The prelude at
    the visited tick evaluates the exact per-order forms (and the exact
    elif-chain shadowing); this class only guarantees no such tick is
    skipped."""

    __slots__ = ("g", "acct", "short", "long", "bids", "asks",
                 "cb_max", "cb_min", "ca_max", "ca_min",
                 "a_bid", "a_ask", "const", "bal",
                 "cand_close_up", "cand_close_dn", "cand_bite",
                 "cand_latch_pct", "cand_latch_money", "degenerate",
                 "seen_epoch", "times", "keys", "cur_day", "swap_active",
                 "day_stepped", "hourly_conv", "times_i8", "cur_hour")

    def __init__(self, g, acct, short_engine, long_engine,
                 bids, asks, cb_max, cb_min, ca_max, ca_min, times, keys):
        self.g = g
        self.acct = acct
        self.short = short_engine
        self.long = long_engine
        self.bids = bids
        self.asks = asks
        self.cb_max, self.cb_min = cb_max, cb_min
        self.ca_max, self.ca_min = ca_max, ca_min
        self.times = times
        # T-222: MinuteKeys, not a full-length `days` array. The walker needs
        # exactly two answers - which calendar day tick i is in, and where
        # that day ends - and both come from the tape's own int64 view; the
        # int64 `days` array this used to carry was 8 bytes per tick of
        # PRIVATE memory per worker for numbers already in the shared mmap.
        self.keys = keys
        # swap is the only accrued term that steps WITHIN a basket's life (per
        # rollover / calendar day); commission is constant per basket. Only the
        # swap step needs per-day recompute + day-bounded searches below.
        self.swap_active = (short_engine.swap_settings is not None
                            or long_engine.swap_settings is not None)
        # conversion day-factor (core #108 UPDATE 36) steps at the same
        # calendar-day boundary as swap - reuse the identical epoch/capping
        # machinery whenever EITHER is active
        self.day_stepped = (self.swap_active
                            or short_engine._swap_rate_at is not None
                            or long_engine._swap_rate_at is not None)
        # conv_mark_hourly (core #108 UPDATE 49): the conversion factor steps
        # HOURLY under the per-set flag - the walker's affine const then
        # prices only the current HOUR, so searches are capped at the next
        # hour boundary (same machinery as the day cap, 24x finer; the swap
        # part of const still only changes daily - the extra recomputes are
        # correctness-neutral). Active only when a conversion feed is wired.
        self.hourly_conv = (
            (short_engine._swap_rate_at is not None or long_engine._swap_rate_at is not None)
            and (getattr(short_engine.settings, "conv_mark_hourly", False)
                 or getattr(long_engine.settings, "conv_mark_hourly", False)))
        self.times_i8 = times.view("i8") if self.hourly_conv else None
        self.cur_hour = -1
        self.cur_day = -1
        self.seen_epoch = None
        self.recompute(times[0] if times.shape[0] else None)

    def recompute(self, t) -> None:
        lo, so = self.long.orders, self.short.orders
        # day conversion factor (core #108 UPDATE 36): scales the PRICE part
        # of profit_clear to the day's contemporaneous rate, exactly like
        # tick_prelude's _conv_day_factor call - keyed on the calendar day,
        # so it is constant within each day-bounded search segment and the
        # affine form stays exact. 1.0 with no conversion feed.
        fl = self.long._conv_day_factor(t) if t is not None else 1.0
        fs = self.short._conv_day_factor(t) if t is not None else 1.0
        cl = self.long.contract_size * fl
        cs = self.short.contract_size * fs
        self.a_bid = cl * sum(o.lot for o in lo)
        self.a_ask = -cs * sum(o.lot for o in so)
        # profit_clear, not pips-only (core #108 UPDATE 32): fold the OPEN
        # positions' accrued swap + commission into the affine const so F(t)
        # becomes profit_clear = get_profit_in_currency + commission + swap,
        # matching tick_prelude's exact per-order form (order.mqh:99). commission
        # is constant per basket; swap steps per rollover, so candidate() caps
        # every search at the next calendar-day boundary and recompute()s there
        # - const then carries THIS day's swap and the affine form is exact
        # within the day. _accrued_open_costs is cached per (basket_ver, day),
        # so t only has to fall in the right calendar day (0 with no orders).
        self.const = (cs * sum(o.lot * o.open_price for o in so)
                      - cl * sum(o.lot * o.open_price for o in lo)
                      + self.long._accrued_open_costs(t)
                      + self.short._accrued_open_costs(t))
        self.bal = self.acct.balance()
        # negative/zero balance flips the percent-threshold algebra
        # (profit_percent divides by balance) - fall back to per-tick
        self.degenerate = self.bal <= 0.0
        self.cand_close_up = -1
        self.cand_close_dn = -1
        self.cand_bite = -1
        self.cand_latch_pct = -1
        self.cand_latch_money = -1

    def _search(self, thr, up, i, n):
        return _first_affine_cross(
            self.bids, self.asks, self.cb_max, self.cb_min,
            self.ca_max, self.ca_min, self.a_bid, self.a_ask, self.const,
            thr, up, i, n)

    def candidate(self, i: int, n: int, epoch) -> int:
        # per-consumer staleness, same reasoning as _SideWalk.candidate; PLUS a
        # calendar-day change when swap accrues (const carries this day's swap)
        # PLUS an HOUR change when the conversion factor is hourly (U49)
        day_i = self.keys.day(i) if self.day_stepped else 0
        hour_i = (self.times_i8[i] // 3_600_000_000_000) if self.hourly_conv else 0
        if epoch != self.seen_epoch or day_i != self.cur_day or hour_i != self.cur_hour:
            self.seen_epoch = epoch
            self.cur_day = day_i
            self.cur_hour = hour_i
            self.recompute(self.times[i])
        g = self.g
        if self.degenerate:
            return i
        if self.a_bid == 0.0 and self.a_ask == 0.0:
            # both baskets empty: F identically 0 - no positive-threshold
            # condition can fire, and a stale latch is re-evaluated by the
            # prelude at the next visited tick BEFORE anything reads it
            return n
        pct_scale = self.bal / 100.0
        cand = n
        if self.day_stepped:
            # swap AND the conversion day-factor step at the next calendar-day
            # boundary; const/coefficients price only THIS day, so never let a
            # search skip past it. The forced visit there recompute()s with the
            # new day's accrued + factor (a false crossing the affine search
            # found in a later day is capped here and re-found under that
            # day's terms). ~1 extra visit/day.
            day_end = self.keys.next_day_idx(day_i)
            if day_end < cand:
                cand = day_end
        if self.hourly_conv:
            # U49: the conversion factor now steps HOURLY - the affine const
            # prices only THIS hour; cap every search at the next hour
            # boundary (subset of the day cap, 24x finer, ~24 visits/day)
            hour_end = int(np.searchsorted(self.times_i8, (hour_i + 1) * 3_600_000_000_000,
                                           side="left"))
            if hour_end < cand:
                cand = hour_end

        # close-all thresholds (the branch acts the tick it trips)
        up_thr = None
        if g.close_all_by_profit_percent > 0:
            up_thr = g.close_all_by_profit_percent * pct_scale
        if g.close_all_by_profit_money > 0:
            v = g.close_all_by_profit_money
            up_thr = v if up_thr is None else min(up_thr, v)
        if up_thr is not None:
            if self.cand_close_up < i:
                self.cand_close_up = self._search(up_thr, True, i, n)
            cand = min(cand, self.cand_close_up)

        dn_thr = None
        if g.close_all_by_drawdown_percent > 0:
            dn_thr = g.close_all_by_drawdown_percent * pct_scale
        if g.close_all_by_drawdown_money > 0:
            v = g.close_all_by_drawdown_money
            dn_thr = v if dn_thr is None else min(dn_thr, v)
        if dn_thr is not None:
            if self.cand_close_dn < i:
                self.cand_close_dn = self._search(-dn_thr, False, i, n)
            cand = min(cand, self.cand_close_dn)

        # bite region: while dd% >= threshold the EA evaluates the bite
        # branch EVERY tick (interval timing, worse-side pick, and the
        # elif-shadowing of the StopTrade latch all live inside) - the
        # whole region runs per-tick; this search only finds its entry
        if g.bite_by_drawdown_percent > 0 and g.bite_interval_sec > 0:
            if self.cand_bite < i:
                self.cand_bite = self._search(
                    -g.bite_by_drawdown_percent * pct_scale, False, i, n)
            cand = min(cand, self.cand_bite)

        # StopTrade hysteresis latches: only the TRANSITIONS need visiting
        # (state is what later gate evaluations read); off == 0 never
        # latches - the instantaneous value is recomputed by the prelude
        # at every visited tick, no search needed
        st_pct, st_money = self.acct.latch_state()
        if (g.stop_trade_by_drawdown_percent > 0
                and g.stop_trade_by_drawdown_percent_off != 0):
            if self.cand_latch_pct < i:
                if st_pct:  # unlatch: dd% drops below the OFF level
                    thr = -g.stop_trade_by_drawdown_percent_off * pct_scale
                    self.cand_latch_pct = self._search(thr, True, i, n)
                else:       # latch: dd% reaches the ON level
                    thr = -g.stop_trade_by_drawdown_percent * pct_scale
                    self.cand_latch_pct = self._search(thr, False, i, n)
            cand = min(cand, self.cand_latch_pct)
        if (g.stop_trade_by_drawdown_money > 0
                and g.stop_trade_by_drawdown_money_off != 0):
            if self.cand_latch_money < i:
                if st_money:
                    self.cand_latch_money = self._search(
                        -g.stop_trade_by_drawdown_money_off, True, i, n)
                else:
                    self.cand_latch_money = self._search(
                        -g.stop_trade_by_drawdown_money, False, i, n)
            cand = min(cand, self.cand_latch_money)
        return cand


def run_interleaved_fast(
    short_engine: TickGridEngine,
    long_engine: TickGridEngine,
    ticks: pd.DataFrame,
    account_guards: AccountGuards | None = None,
    deposit: float = 10000.0,
    stop_out_level_percent: float | None = None,
    ledger_sweep: bool = False,
    resume: bool = False,
) -> tuple[list[GridCycleResult], list[GridCycleResult]]:
    """Drop-in fast twin of run_interleaved() - same arguments, same
    results (cycles/realized/stopped_out_at/ledger fields bit-exact), built
    on VectorizedTickGridEngine instances. See the module docstring for the
    sparse-superset design and the validation contract.

    resume=True (T-221 carry-over, 07.09.2026): both engines were seeded from
    a previous run's boundary (engine/basket_state.apply_side_state) and this
    call continues them rather than modelling a fresh EA attach. It is passed
    straight to _prepare_run, which is where both halves of the resume
    treatment live (schedule row already reached, prev-tick for the
    daily-close crossing). Default False is byte-identical to before."""
    for eng in (short_engine, long_engine):
        if not isinstance(eng, VectorizedTickGridEngine):
            raise ValueError(
                "run_interleaved_fast needs VectorizedTickGridEngine instances "
                "(FloatingSegments hooks + _daily_close_idx)")
        if eng.start_time is not None:
            raise ValueError(
                "start_time (deferred set start, PLAN_CORE §2) is not supported by the fast "
                "interleaved driver - its sparse action superset would include pre-start "
                "candidates; use run_interleaved / run_portfolio")

    short_engine._prepare_run(ticks, resume=resume)
    long_engine._prepare_run(ticks, resume=resume)
    share_prepared_arrays(short_engine, long_engine)
    acct = _make_interleaved_account(
        short_engine, long_engine, ticks, account_guards, deposit,
        stop_out_level_percent, _in_run_sweep(ledger_sweep))        # T-600 E4: the mode string "none" is truthy (tick_core._in_run_sweep)

    times = short_engine._rt_times
    bids = short_engine._rt_bids
    asks = short_engine._rt_asks
    n = short_engine._rt_n

    # Minute and day keys for the stop-out visits, the flat-side minute hops
    # and the guard walker's day cap. T-222: the account builds ONE MinuteKeys
    # (a zero-copy int64 view of the tape, plus the mmap sidecar from
    # _precomputed_derived["minutes_i64"] when a caller supplies one - which
    # is what "run_interleaved_fast does not read _precomputed_derived" meant:
    # with stop_out_level_percent=None, the driver's own private `minutes`
    # array bypassed it). Two full-length int64 arrays, 8 bytes per tick each,
    # stop being allocated here.
    keys = acct.time_keys

    if n:
        chunk_starts = np.arange(0, n, _CHUNK)
        cb_max = np.maximum.reduceat(bids, chunk_starts)
        cb_min = np.minimum.reduceat(bids, chunk_starts)
        ca_max = np.maximum.reduceat(asks, chunk_starts)
        ca_min = np.minimum.reduceat(asks, chunk_starts)
    else:
        cb_max = cb_min = ca_max = ca_min = np.empty(0)

    # segment-based floating curves (identical mechanics to the single-side
    # fast run()); the dense per-tick append inside _step_tick is disabled -
    # the segments carry the curve, materialized lazily by the property.
    # collect_float_curve=False from the CONSTRUCTOR now honestly disables
    # the segments too (2026-07-10, бенчмарк XAUUSD: на плотных прогонах с
    # активными гардами сегмент на каждый посещённый тик стоил гигабайты
    # RSS и ~10% CPU, а батчи сверки/бенчи кривую не читают вовсе)
    record_curve = False
    for eng in (short_engine, long_engine):
        want_curve = eng._collect_float_curve
        record_curve = record_curve or want_curve
        eng._collect_float_curve = False
        eng._float_segments = (FloatingSegments(eng.contract_size, eng.is_buy)
                               if want_curve else None)
        eng._float_mat = None
        eng._curve_times = times
        eng._curve_prices = bids if eng.is_buy else asks
        eng._daily_cross_key = None

    walk_s = _SideWalk(short_engine, bids, asks, cb_max, cb_min, ca_max, ca_min)
    walk_l = _SideWalk(long_engine, bids, asks, cb_max, cb_min, ca_max, ca_min)
    guard_walk = None
    if account_guards is not None:
        # calendar-day key (UTC) - the rollover granularity of
        # _accrued_open_costs' swap cache; _GuardWalk caps its affine searches
        # at each day boundary so const's swap stays current (core #108
        # UPDATE 32). T-222: the SAME MinuteKeys answers it (day == minute //
        # 1440 == ns // 86400e9, exactly), so the separate `days` array is gone.
        guard_walk = _GuardWalk(account_guards, acct, short_engine, long_engine,
                                bids, asks, cb_max, cb_min, ca_max, ca_min, times, keys)

    prelude = acct.tick_prelude
    step_short = short_engine._step_tick
    step_long = long_engine._step_tick
    acct_sweep = acct.sweep  # None unless ledger_sweep

    def epoch_key():
        return (short_engine._basket_ver, long_engine._basket_ver,
                acct.latch_state())

    i = 0
    seg_start = 0
    so_cand = 0 if stop_out_level_percent is not None and n else n
    stopped = False

    while i < n:
        ek = epoch_key()

        e = walk_s.candidate(i, n, times, keys, ek)
        if e > i:
            c = walk_l.candidate(i, n, times, keys, ek)
            if c < e:
                e = c
        if e > i and guard_walk is not None:
            c = guard_walk.candidate(i, n, ek)
            if c < e:
                e = c
        if e > i and so_cand < e:
            e = so_cand
        if e >= n:
            break

        # floating for the skipped stretch (baskets provably unchanged);
        # the visited tick itself is recorded AFTER the prelude - the slow
        # driver's per-tick append happens after prelude mutations too
        if record_curve and e > seg_start:
            short_engine._record_floating_pnl_range(times, bids, asks, seg_start, e)
            long_engine._record_floating_pnl_range(times, bids, asks, seg_start, e)

        outcome = prelude(e)
        if outcome == _PRELUDE_STOP:
            stopped = True
            seg_start = e
            i = e + 1
            break
        if outcome == _PRELUDE_SKIP:
            # close-all guard fired: the EA's tick_handler returns before
            # the side handlers - no floating point for this tick (slow
            # `continue`s past the append inside _step_tick)
            if acct_sweep is not None:
                acct_sweep()  # withdrawn must be current before the next
                # iteration's guard-threshold recompute (slow sweeps at
                # EVERY tick before the guards read the balance)
            seg_start = e + 1
            i = e + 1
            if so_cand <= e:
                so_cand = keys.next_minute_idx(e)
            continue

        # tick e's own floating point, exactly where slow records it: after
        # the prelude, before each side's own mutations; a side inside
        # pending mode records via the per-tick hook instead
        if record_curve:
            if not short_engine._pending_machinery_live():
                short_engine._record_floating_pnl_range(times, bids, asks, e, e + 1)
            if not long_engine._pending_machinery_live():
                long_engine._record_floating_pnl_range(times, bids, asks, e, e + 1)
        # a pending-mode side whose quiet stretch was just skipped needs its
        # bracket refresh replayed at the PRE-visit tick's spread: fills at
        # e read brackets from tick e-1's refresh in the per-tick order
        if e > seg_start:
            if short_engine._pending_machinery_live():
                short_engine._pending_replay_brackets(e)
            if long_engine._pending_machinery_live():
                long_engine._pending_replay_brackets(e)
        seg_start = e + 1

        nxt = step_short(e)
        if nxt != e + 1:
            raise RuntimeError(f"short side stepped {e}->{nxt}: lockstep broken")
        nxt = step_long(e)
        if nxt != e + 1:
            raise RuntimeError(f"long side stepped {e}->{nxt}: lockstep broken")
        if acct_sweep is not None:
            acct_sweep()  # see the SKIP branch's comment

        if so_cand <= e:
            so_cand = keys.next_minute_idx(e)
        i = e + 1

    if record_curve and not stopped and seg_start < n:
        short_engine._record_floating_pnl_range(times, bids, asks, seg_start, n)
        long_engine._record_floating_pnl_range(times, bids, asks, seg_start, n)
    for eng in (short_engine, long_engine):
        if eng._float_segments is not None:
            eng._float_segments.finalize()

    acct.finish()
    return short_engine._finish_run(), long_engine._finish_run()
