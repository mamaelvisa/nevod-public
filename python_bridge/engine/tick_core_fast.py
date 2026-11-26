"""Vectorized TickGridEngine - same state-transition logic (inherits every
_open_first_order/_add_level/_close_all/_tp_price/_maybe_apply_ct_timer
method from TickGridEngine unchanged), only run() differs: instead of a
Python-level per-tick loop, it vectorizes the "find the next tick where
something happens" search with numpy, and only runs Python code at actual
state-transition points (opens/closes/adds/ct-checks).

This is NOT an approximation - between two state transitions, the TP price
and next-level price are both fixed (confirmed: level_without_loss_price()
is mathematically always exactly the weighted-average price, independent of
whatever "current price" is passed to it - so TP genuinely does not move on
its own between events). Three event types can fire inside an interval:
1. price crosses the TP threshold (close-side price) - located via
   per-chunk price extremes (speed step 2A), skipping whole 4096-tick
   blocks that provably cannot contain a crossing
2. price crosses the next-level threshold (open-side price) - same chunked
   search, in the EA's own distance float form
3. a take_profit_control_timing deadline is reached (a time boundary,
   independent of price) - see tick_core.py's ct-timer docstring. The
   override decision is static between basket mutations, so one genuine
   evaluation per stretch decides and every later deadline collapses to
   the EA's tick-anchored timer reset - a long vectorized jump still can
   NOT sail past a moment where the real EA would have quietly shrunk its
   TP target.

Floating P&L for a FIXED open basket is linear in price, so the equity
curve for a whole skipped interval is reconstructed via one vectorized
linear expression per interval - no per-tick Python calls, and no loss of
resolution for the Ulcer Index either.

Must be cross-validated against TickGridEngine (the slow, trace-verified
reference) on identical input before being trusted - see
tests/test_tick_core_fast.py.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import gating, tiers
from .derived_prep import shared_bar_range_pips
from .floating_segments import FloatingSegments
from .orders import GridCycleResult
from .tick_core import TickGridEngine

_CHUNK = 4096


def _first_tp_cross(prices, chunk_ext, start, end, tp, is_buy):
    """First tick index in [start, end) whose close-side price crosses tp
    (bid >= tp for a buy basket, ask <= tp for a sell one), or end if none.

    chunk_ext holds the per-_CHUNK max (buy) / min (sell) of prices: a
    chunk whose extreme doesn't cross tp cannot contain a crossing tick
    (raw >=/<= on prices, no arithmetic involved), so whole chunks are
    skipped without touching their ticks. A partial chunk (the one holding
    start, or the one cut by end) still uses its FULL-chunk extreme, so it
    can prefilter as a false positive - the in-chunk mask then finds
    nothing and the scan moves on; false negatives are impossible (the
    extreme covers a superset of the masked ticks)."""
    if start >= end:
        return end
    c0 = start // _CHUNK
    c1 = (end - 1) // _CHUNK
    ext = chunk_ext[c0:c1 + 1]
    cand = np.flatnonzero(ext >= tp) if is_buy else np.flatnonzero(ext <= tp)
    for rc in cand:
        c = c0 + int(rc)
        lo = max(start, c * _CHUNK)
        hi = min(end, (c + 1) * _CHUNK)
        seg = prices[lo:hi]
        idx = np.flatnonzero(seg >= tp) if is_buy else np.flatnonzero(seg <= tp)
        if idx.size:
            return lo + int(idx[0])
    return end


def _first_add_cross(prices, chunk_ext, start, end, last_price, step, is_buy, memo):
    """First tick index in [start, end) where the grid-step distance from
    last_price crosses step, or end if none. The comparison is the
    DISTANCE form everywhere - fl(last - ask) >= step (buy) /
    fl(bid - last) >= step (sell), the EA's own get_distance() float path
    (an anchor+step threshold rounds differently on exact-touch ticks, see
    ENGINE_PARITY 3.1). The chunk prefilter applies the SAME distance form
    to the chunk extreme (ask-min for buy, bid-max for sell): fl(x - y) is
    monotone in both operands, so max_j fl(bid_j - last) ==
    fl(max_j bid_j - last) - the prefilter is exact, not an approximation.
    Partial chunks can false-positive exactly like in _first_tp_cross.

    memo ([chunk_id, ndarray of absolute candidate indices]) carries the
    current chunk's candidate list across gate-blocked continuations
    within ONE interval walk (last_price/step/end are constants there), so
    a blocked stretch costs one searchsorted per candidate instead of a
    fresh chunk scan. Callers MUST pass a fresh [-1, None] per walk."""
    if start >= end:
        return end
    c = start // _CHUNK
    if memo[0] == c:
        arr = memo[1]
        k = int(arr.searchsorted(start))
        if k < len(arr):
            return int(arr[k])
        c += 1
    c1 = (end - 1) // _CHUNK
    if c > c1:
        return end
    ext = chunk_ext[c:c1 + 1]
    dist_ext = (last_price - ext) if is_buy else (ext - last_price)
    for rc in np.flatnonzero(dist_ext >= step):
        c2 = c + int(rc)
        lo = max(start, c2 * _CHUNK)
        hi = min(end, (c2 + 1) * _CHUNK)
        seg = prices[lo:hi]
        dist = (last_price - seg) if is_buy else (seg - last_price)
        idx = np.flatnonzero(dist >= step)
        if idx.size:
            memo[0] = c2
            memo[1] = lo + idx
            return lo + int(idx[0])
    return end


def _gallop_tp_cross(prices, chunk_ext, start, end, thr, is_buy):
    """_first_tp_cross under a galloping window. A threshold that stays
    uncrossed for months would cost one flatnonzero over EVERY chunk
    extreme up to `end` per candidate computation; growing windows keep
    the work proportional to the answer's distance instead. A window edge
    is never a correctness boundary - a sub-window miss just widens the
    next window, and the underlying comparison forms are untouched."""
    win = _CHUNK * 8
    s = start
    while s < end:
        e = min(end, s + win)
        j = _first_tp_cross(prices, chunk_ext, s, e, thr, is_buy)
        if j < e:
            return j
        s = e
        win *= 4
    return end


def _gallop_add_cross(prices, chunk_ext, start, end, last_price, step, is_buy):
    """_first_add_cross under the same galloping window (fresh memo per
    sub-window: anchor/step are constants within one candidate call)."""
    win = _CHUNK * 8
    s = start
    while s < end:
        e = min(end, s + win)
        j = _first_add_cross(prices, chunk_ext, s, e, last_price, step,
                             is_buy, [-1, None])
        if j < e:
            return j
        s = e
        win *= 4
    return end


class VectorizedTickGridEngine(TickGridEngine):
    # engine/checkpoint.py's guard (see load_checkpoint): this class honours a
    # PICKLED checkpoint's mid-schedule position - run(resume=True) re-derives
    # settings at the restored _sched_next_row and _sync_schedule leaves them
    # alone (the 2026-07-13 two-part fix). TickGridEngine also has a `resume`
    # parameter since T-221, but only for the JSON carry-over path, which
    # carries the cursor position in the state file - hence the explicit
    # declaration instead of the old signature probe.
    supports_checkpoint_resume = True

    def _daily_close_idx(self, times: np.ndarray, start: int, n: int) -> int:
        """Index of the first tick AFTER start that crosses the
        CloseAllOrders_EveryDay (hour, minute) boundary relative to its
        predecessor tick, or n if the feature is off. Mirrors
        gating.should_force_close_daily()'s consecutive-tick comparison
        (including the cross-midnight arm) so the interval walk stops AT
        the crossing tick and the per-iteration check at the loop top
        fires on it - without this cap a long event-driven interval could
        sail straight past a forced daily close. The feature is off (None)
        in every current config, so the usual cost is one attribute
        check; the crossing table is built lazily, keyed on the (hour,
        minute) value in case a schedule row ever changes it."""
        daily = self.settings.close_all_orders_daily_time
        if daily is None:
            return n
        if self._daily_cross_key != daily:
            hour, minute = daily
            target = hour * 60 + minute
            days = times.astype("datetime64[D]")
            md = ((times - days) // np.timedelta64(1, "m")).astype(np.int64)
            prev_md, cur_md = md[:-1], md[1:]
            cross = np.where(
                days[1:] == days[:-1],
                (prev_md < target) & (target <= cur_md),
                (target > prev_md) | (target <= cur_md),
            )
            self._daily_cross_idx = np.flatnonzero(cross) + 1
            self._daily_cross_key = daily
        arr = self._daily_cross_idx
        k = int(arr.searchsorted(start + 1))
        return int(arr[k]) if k < len(arr) else n

    def _schedule_change_idx(self, times: np.ndarray, last_processed_time, n: int) -> int:
        """Index of the first tick that TRADES the next schedule row - n if
        there's no schedule attached, or no further row past the one
        currently in force. Rows apply in the EA's post_tick_handler
        (bridge_replay), i.e. AFTER the tick's trading logic, so the row in
        force is the one as of the last PROCESSED tick and the next row is
        first traded ONE TICK AFTER the first tick at/after its time.
        Mirrors _ct_deadline_idx()'s role as a genuine
        interval boundary the vectorized search must not skip past, so a
        mid-interval grid_step/open_positions/etc. change (a real
        supervisor/ADX-regime decision) never gets silently missed."""
        if self.schedule is None:
            return n

        # _sync_schedule (always called earlier in the same iteration)
        # keeps the watermark: next unapplied row = self._sched_next_row
        next_row_idx = self._sched_next_row
        if next_row_idx >= len(self.schedule.times):
            return n

        idx = int(times.searchsorted(self.schedule.times[next_row_idx], side="left")) + 1
        return min(idx, n)

    def _sync_schedule(self, last_processed_time) -> None:
        """Settings in force for the CURRENT tick = rows applied through the
        last PROCESSED tick (post_tick_handler semantics - see
        _schedule_change_idx). None = no tick processed yet: the EA's very
        first tick trades on its input defaults (= base settings). Applies
        via ScheduleCursor (only landed rows - bridge_replay semantics),
        not the fully-chained settings_at_time view.

        O(1) amortized: index_for_time's per-call searchsorted was 28.7%
        of a whole run (py-spy 2026-07-08, one call per outer iteration =
        per flat tick) - replaced by a monotone next-row watermark that
        only advances when the last processed tick actually crossed it.

        2026-07-13 fix (checkpoint/resume - see engine/checkpoint.py):
        last_processed_time is a per-run() LOCAL, so it's None on the
        FIRST tick of every run() call, including a checkpoint-RESUMED
        one - this used to unconditionally reset settings to native EA
        input defaults there, discarding a correctly-restored mid-
        schedule position for one tick (real bug found live: a resumed
        run spuriously added an extra grid level a genuine continuous
        run never would). _sched_row_dirty is the right signal to tell
        the two cases apart WITHOUT a new parameter here: run()'s own
        fresh-start setup deliberately forces it True (the whole point
        of "force the first post-tick sync to apply" - see run()'s own
        comment); a resumed engine's checkpoint carries whatever
        _sched_row_dirty its source engine had, correctly False once
        that engine's own first-tick sync had already resolved it. So:
        only reset to native defaults if genuinely dirty; a resumed,
        already-settled engine's settings are left exactly as the
        checkpoint restored them, and the catch-up loop below still
        correctly picks up any FURTHER rows once a real
        last_processed_time is available."""
        if self.schedule is None:
            return
        if last_processed_time is None:
            if self._sched_row_dirty:
                self.settings = self._sched_cursor.settings_for_index(-1)
            return
        sched_times = self.schedule.times
        n_rows = len(sched_times)
        advanced = False
        while self._sched_next_row < n_rows and last_processed_time >= sched_times[self._sched_next_row]:
            self._sched_next_row += 1
            advanced = True
        if advanced or self._sched_row_dirty:
            self.settings = self._sched_cursor.settings_for_index(self._sched_next_row - 1)
            self._sched_row_dirty = False
            self._basket_ver += 1  # row change moves TP tiers - invalidate TP caches

    # --- piecewise-analytic floating curve (speed step 2B) ----------------
    # The fast engine records floating P&L as SEGMENTS (one per interval
    # jump) instead of one float per tick - see engine/floating_segments.py
    # for the representation and the bit-exactness contract. The
    # floating_pnl_curve property below keeps the old dense-CurveBuffer
    # interface working (tests, legacy consumers) by materializing lazily;
    # production consumers should read through floating_segments /
    # ffill_floating / floating_at_time and never pay for materialization.

    @property
    def floating_pnl_curve(self):
        seg = self._float_segments
        if seg is not None and seg._frozen:
            if self._float_mat is None:
                self._float_mat = seg.materialize(self._curve_times, self._curve_prices)
            return self._float_mat
        return self._float_buf

    @floating_pnl_curve.setter
    def floating_pnl_curve(self, buf):
        # base __init__ (and tests) assign a plain CurveBuffer through here
        self._float_buf = buf
        self._float_segments = None
        self._float_mat = None

    @property
    def floating_segments(self):
        return self._float_segments

    def ffill_floating(self, lo: int, hi: int) -> np.ndarray:
        """This side's floating P&L for ticks [lo, hi), bit-identical to
        stop_out.forward_fill_series(engine.floating_pnl_curve, times[lo:hi])
        but without materializing anything full-length."""
        return self._float_segments.ffill_values(self._curve_times, self._curve_prices, lo, hi)

    def floating_at_time(self, t) -> float:
        """stop_out._floating_pnl_at() semantics against this side's curve."""
        return self._float_segments.value_at_time(self._curve_times, self._curve_prices, t)

    def hourly_floating_extremes(self, edge_idx: np.ndarray):
        """(min, max, close) of this side's floating P&L per bucket bounded
        by tick indices edge_idx - see FloatingSegments.hourly_extremes."""
        return self._float_segments.hourly_extremes(self._curve_times, self._curve_prices, edge_idx)

    def _record_floating_tick(self, i: int, time, value: float) -> None:
        # Pending-mode (op_stop) per-tick floating hook. Record a COALESCIBLE
        # LINEAR segment from the OPEN basket, NOT a literal per-tick value:
        # unfilled pending stops contribute nothing to floating (only
        # self.orders do), so between fills the basket is unchanged and
        # consecutive pending ticks merge into ONE segment - O(fills) instead
        # of O(ticks). Fixes the op_stop memory blowup (task #20/#19: a gappy
        # config kept the ladder live most of the year -> ~13M literal floats
        # -> ~10GB -> swap thrash). The passed-in `value` (per-order-sum
        # _floating_pnl at close_side_price) and this segment's analytic
        # contract*(p*L - W) agree to ~1e-13 (float summation order) - the
        # SAME gap the fast engine's NON-pending curve already carries vs the
        # slow per-order sum (parity tests allclose 1e-9; determinism rounds
        # to 4 digits), so `value` is recomputed analytically at read time and
        # intentionally unused here. Mirrors _record_floating_pnl_range.
        if self._float_segments is None:
            return
        if self.orders:
            total_lot = sum(o.lot for o in self.orders)
            weighted_sum = sum(o.open_price * o.lot for o in self.orders)
            self._float_segments.add_range(i, i + 1, total_lot, weighted_sum)
        else:
            self._float_segments.add_range(i, i + 1, 0.0, 0.0)

    def _record_floating_pnl_range(self, times, bids, asks, start, end) -> None:
        if self._float_segments is None or start >= end:
            return
        if not self.orders:
            self._float_segments.add_range(start, end, 0.0, 0.0)
            return
        total_lot = sum(o.lot for o in self.orders)
        weighted_sum = sum(o.open_price * o.lot for o in self.orders)
        self._float_segments.add_range(start, end, total_lot, weighted_sum)

    # --- pending-mode (op_stop ladder) event skip ------------------------
    #
    # While _pending_machinery_live() the engines run the shared per-tick
    # _pending_mode_step(). That step is only OBSERVABLE (mutates anything
    # beyond the floating curve / the spread-tracked pending brackets) on
    # ticks where one of a small set of price/time conditions fires; every
    # other tick is provably inert. _pending_skip_candidate() returns the
    # first tick index that COULD fire one of them - a false positive is
    # harmless (the visited step just does nothing, exactly like per-tick),
    # a false negative is impossible because every condition is bounded by
    # the same comparison forms the step itself uses. The skipped stretch
    # is then replayed by _pending_fast_forward(): one coalescible floating
    # segment plus ONE bracket refresh at the last skipped tick's spread -
    # per-tick refreshes are a pure function of (tp, spread_t) between
    # mutations, so only the last one is ever observable (fills at the
    # visited tick read brackets from the PREVIOUS tick, per-tick order).

    def _pending_skip_candidate(self, times, bids, asks, i: int, hi: int,
                                bid_max, bid_min, ask_max, ask_min) -> int:
        """First tick index in [i, hi] the pending-mode step must visit, or
        i when the current state disallows skipping (per-tick fallback):
        an armed ladder-retry re-evaluates the margin gate every tick, the
        tp-invalid fallback consumes the next two _tp_and_hit calls, a due
        first-tick/uninitialized ct check acts on the next quiet tick,
        a pending FarPendingOrdersDelete fires at this tick's own refresh,
        and (T-523, R1) a DUE IDLE RE-ALIGNMENT of the op_stop ladder acts on
        the next idle tick - see _idle_align_due.

        Event candidates (min wins; each bounds the next scan's window):
          - ct deadline (searchsorted, EA whole-second anchoring),
          - basket-TP cross on the close side,
          - top-rung stop fill on the open side,
          - fuse TP/SL touch on the close side,
          - add-distance cross on the open side (the EA's distance form
            via _first_add_cross - gate-blocked candidates degenerate to
            per-tick visits, preserving cooldown side effects tick-exact).
        """
        if hi <= i + 1:
            return i
        # T-523 (R1): the idle re-alignment is a STATE the shared step acts on at
        # the first idle tick after a rung fill (_maybe_align_on_idle, the EA's
        # second alignment call site) - nothing in the event list below would
        # land on that tick, so a skip sailed past it and the rungs stayed where
        # the fill left them. Visit per tick while it is due: the visited tick
        # aligns, the latch ends the state, and the skipping resumes.
        if (self._pending_ladder_retry is not None or self._tp_invalid_stage
                or not self.orders or self._idle_align_due()):
            return i
        # T-351: the partial exit is a TICK predicate, so a pending-mode skip
        # would sail straight past it - the drain lives in the shared
        # _pending_mode_step and only fires on VISITED ticks. _pe_candidate
        # returns i when the predicate is already true (including a drain
        # the trade break refused, which must be retried per tick until the
        # session opens) and the age deadline otherwise.
        pe = self._pe_candidate(times, i, hi)
        if pe <= i:
            return i
        # T-514: the risk-off FLATTEN is a tick predicate of the same kind (a
        # state: gate on AND book heavy), and its action lives in the shared
        # _pending_mode_step, so the skip must be bounded by it for the same
        # reason. rf <= i is "armed already" - including a flatten the trade
        # break refused, which retries per tick; otherwise it is the first tick
        # of the next gate window on a heavy book. (The drain, mode H, is in pe
        # above: _pe_candidate asks for both.)
        s = self.settings
        rf = (self._riskoff_candidate(times, i, hi, False)
              if s.riskoff_book_lots > 0.0 else hi)
        if rf <= i:
            return i
        timing = s.take_profit_control_timing
        if timing != 0 and (self._ct_first_tick_pending
                            or self._ct_last_reset_time is None):
            return i
        is_buy = self.is_buy
        ref = bids[i] if is_buy else asks[i]
        tp = self._tp_price(ref)

        if s.far_pending_orders_delete != "delete_none" and self.pending_stops:
            if is_buy:
                beyond = any(p.price >= tp for p in self.pending_stops)
            else:
                beyond = any(p.price <= tp for p in self.pending_stops)
            if beyond and (s.far_pending_orders_delete == "delete_all_always"
                           or self._all_order_count() >= s.max_open_orders):
                return i

        cand = hi
        if pe < cand:                       # T-351 age deadline
            cand = pe
        if rf < cand:                       # T-514 next risk-off gate window
            cand = rf
        if timing != 0:
            # deadline anchored at the reset tick's WHOLE second - the same
            # form _maybe_apply_ct_timer compares with (task #105 semantics)
            ct_sec = self._ct_last_reset_time.astype("datetime64[s]").astype("datetime64[ns]")
            ct_idx = int(times.searchsorted(
                ct_sec + np.timedelta64(int(timing), "s"), side="left"))
            if ct_idx <= i:
                return i  # overdue - fires on this quiet tick
            if ct_idx < cand:
                cand = ct_idx

        # T-134 decay deadline: _update_decay flips only on a VISITED tick
        # (the per-tick step calls it), so the deadline must bound the skip -
        # otherwise the take decays LATE and slow/fast diverge.
        decay_dl = self._decay_deadline()
        if decay_dl is not None and not self._decay_active:
            d_idx = int(times.searchsorted(decay_dl, side="left"))
            if d_idx <= i:
                return i  # overdue - decays on this tick's own step
            if d_idx < cand:
                cand = d_idx

        # T-613 stage A deadline: the same bound for the conditional tier gate
        # (_update_age_tier flips only on a visited tick).
        age_dl = self._age_tier_deadline()
        if age_dl is not None and not self._age_tier_active:
            a_idx = int(times.searchsorted(age_dl, side="left"))
            if a_idx <= i:
                return i  # overdue - the gate arms on this tick's own step
            if a_idx < cand:
                cand = a_idx

        close_prices, close_ext = (bids, bid_max) if is_buy else (asks, ask_min)
        cand = _gallop_tp_cross(close_prices, close_ext, i, cand, tp, is_buy)

        # T-151 money-close trigger: a close-side price level, the same
        # comparison form as the TP cross. Midnight moves the threshold via
        # swap, so the skip is additionally bounded by the calendar-day
        # boundary while the lever is armed - the visited boundary tick is a
        # harmless no-op step that recomputes the trigger for the new day.
        money_thr = self._money_close_trigger(times[i])
        if money_thr is not None:
            # T-242: a NEGATIVE threshold is a money STOP - same close-side
            # price array, but the comparison (and therefore the chunk
            # extreme that prefilters it) points the other way. All four
            # extrema are already parameters of this method, exactly like
            # the fuse-SL below. For X > 0 this reduces to (close_ext,
            # is_buy) unchanged.
            m_dir = self._money_close_dir_buy()
            if is_buy:
                money_ext = bid_max if m_dir else bid_min
            else:
                money_ext = ask_max if m_dir else ask_min
            if i < cand:
                cand = _gallop_tp_cross(close_prices, money_ext, i, cand,
                                        money_thr, m_dir)
            if self.swap_settings is not None:
                day_next = (times[i].astype("datetime64[D]")
                            + np.timedelta64(1, "D")).astype("datetime64[ns]")
                d_end = int(times.searchsorted(day_next, side="left"))
                if d_end < cand:
                    cand = d_end

        # T-415: та же причина, что и у денежного порога выше - со взведённым
        # рычагом полночь двигает САМУ цель тейка, а `tp` сюда передан
        # вычисленным ДО скипа. Без этой обрезки скип перепрыгнул бы через
        # ролловер со старой линией.
        if (self.orders and self._noloss_swap_on()
                and self.swap_settings is not None):
            day_next = (times[i].astype("datetime64[D]")
                        + np.timedelta64(1, "D")).astype("datetime64[ns]")
            d_end = int(times.searchsorted(day_next, side="left"))
            if d_end < cand:
                cand = d_end

        if self.pending_stops and i < cand:
            # top rung fills first (deepest-first execution): buy-stops on a
            # rising ask, sell-stops on a falling bid - same >=/<= compare
            rung = self.pending_stops[-1].price
            if is_buy:
                cand = _gallop_tp_cross(asks, ask_max, i, cand, rung, True)
            else:
                cand = _gallop_tp_cross(bids, bid_min, i, cand, rung, False)

        if self._fuse_alive and i < cand:
            ftp = fsl = None
            for o in self.orders:
                if o.fuse_tp is None:
                    continue
                if ftp is None:
                    ftp = o.fuse_tp
                else:
                    ftp = min(ftp, o.fuse_tp) if is_buy else max(ftp, o.fuse_tp)
                if o.fuse_sl is not None:
                    if fsl is None:
                        fsl = o.fuse_sl
                    else:
                        fsl = max(fsl, o.fuse_sl) if is_buy else min(fsl, o.fuse_sl)
            if ftp is not None:
                if is_buy:
                    cand = _gallop_tp_cross(bids, bid_max, i, cand, ftp, True)
                else:
                    cand = _gallop_tp_cross(asks, ask_min, i, cand, ftp, False)
            if fsl is not None and i < cand:
                if is_buy:
                    cand = _gallop_tp_cross(bids, bid_min, i, cand, fsl, False)
                else:
                    cand = _gallop_tp_cross(asks, ask_max, i, cand, fsl, True)

        if self._all_order_count() < s.max_open_orders and i < cand:
            # the step's own anchor/tier forms: deepest of orders+rungs,
            # tier step at _next_level() (NOT the flat-walk orders[-1] pair)
            anchor = self._deepest_price()
            step = self._add_step(self._pips_to_price(
                tiers.grid_step_pips(s, self._next_level())))
            open_prices, open_ext = (asks, ask_min) if is_buy else (bids, bid_max)
            cand = _gallop_add_cross(open_prices, open_ext, i, cand,
                                     anchor, step, is_buy)
        return cand

    def _pending_fast_forward(self, times, bids, asks, spread_points,
                              i: int, j: int) -> None:
        """Replay the quiet stretch [i, j) in O(1): the floating curve gets
        one coalescible segment (identical to j-i per-tick hook calls), and
        the brackets get the ONE refresh whose values the visited tick j
        can observe - f(tp, spread[j-1]), tp being basket-version-cached
        and unchanged across a quiet stretch by construction."""
        self._record_floating_pnl_range(times, bids, asks, i, j)
        if self.pending_stops:
            ref = bids[j - 1] if self.is_buy else asks[j - 1]
            self._refresh_pending_brackets(self._tp_price(ref), spread_points[j - 1])

    def _pending_replay_brackets(self, e: int) -> None:
        """Interleaved-driver twin of _pending_fast_forward's bracket half
        (the driver records floating ranges itself): called before stepping
        visited tick e when ticks were skipped since the last visit."""
        if self.pending_stops:
            ref = self._rt_bids[e - 1] if self.is_buy else self._rt_asks[e - 1]
            self._refresh_pending_brackets(
                self._tp_price(ref), self._rt_spread_points[e - 1])

    def run(self, ticks: pd.DataFrame, resume: bool = False) -> list[GridCycleResult]:
        """resume=True (2026-07-13, checkpoint/resume - see engine/checkpoint.py):
        this call continues an already-open, checkpoint-restored engine
        rather than a genuine fresh EA attach. Default False preserves
        every existing caller's behavior byte-for-byte. When True: the
        schedule setup below still rebuilds a FRESH _sched_cursor from
        self.schedule (self.schedule is deliberately never checkpoint-
        restored - see checkpoint.py's _RESET_ON_RESUME - so a resumed
        continuation gets ITS OWN period's final_stop_trading, not the
        checkpointed one's stale value), but derives self.settings from
        that fresh cursor at the ALREADY-REACHED row
        (_sched_next_row - 1, restored by load_checkpoint()) instead of
        settings_for_index(-1)'s native EA-attach defaults, and leaves
        _sched_next_row/_sched_row_dirty exactly as the checkpoint
        restored them. _sync_schedule()'s first-tick branch then honors
        that (via the still-False _sched_row_dirty it inherited) instead
        of overwriting it with native defaults."""
        if self.start_time is not None:
            raise ValueError(
                "start_time (deferred set start, PLAN_CORE §2) is not supported by the fast "
                "engine - its candidate scan would propose pre-start actions; use TickGridEngine")
        times = ticks["time"].values
        bids = ticks["bid"].to_numpy()
        asks = ticks["ask"].to_numpy()
        n = len(ticks)

        # spread_pad_pips + force_max_spread (see EngineSettings): the whole
        # pad/clamp pipeline now runs through engine/spread_prep (2026-07-29,
        # the gold-night memory bomb): on big mmap windows the padded arrays
        # are built ONCE into on-disk .npy caches and every worker mmap-shares
        # them, instead of each process holding a private full-window copy.
        # Bit-identical to the old in-place blocks (same elementwise
        # expressions - pinned by tests/test_spread_prep.py); pad+force both
        # off -> identity passthrough, the determinism reference path is
        # untouched. vol-candle below stays on the ORIGINAL ticks.
        _pad = float(getattr(self.settings, "spread_pad_pips", 0.0) or 0.0)
        _force_max = getattr(self.settings, "force_max_spread", False) and self.settings.max_spread > 0
        if _pad > 0.0 or _force_max:
            from .spread_prep import prepare_spread_arrays
            bids, asks = prepare_spread_arrays(
                bids, asks, _pad, self.pip_size, _force_max,
                self.settings.max_spread, self._bit_mult, self.point_size)

        # int point count, like SymbolInfoInteger(SYMBOL_SPREAD) - see the
        # reference engine's run() for why not the raw float division.
        # Chunked (task A, 2026-07-20): the one-liner held THREE full-length
        # transients at once ((asks-bids), the division, rint) - 300MB+ per
        # year window on top of the (required) result; per-chunk compute
        # into a preallocated buffer bounds that at ~2x16MB. Bit-identical:
        # same elementwise ops on the same values, just in slices.
        spread_points = np.empty(len(bids), dtype=np.float64)
        for _s in range(0, len(bids), 2_000_000):
            _e = min(_s + 2_000_000, len(bids))
            np.rint((asks[_s:_e] - bids[_s:_e]) / self.point_size,
                    out=spread_points[_s:_e])
        # T-222: the same _precomputed_derived / mmap-sidecar path the
        # reference engine's _prepare_run takes (the fast single-side run()
        # prepares its own arrays inline and used to ignore both) - 8 bytes
        # per tick that were private in every worker for an identical array.
        pre = getattr(self, "_precomputed_derived", None) or {}
        bar_range_pips = pre.get("bar_range_pips")
        if bar_range_pips is None:
            if self.settings.vol_candle_max_size != 0:
                bar_range_pips = shared_bar_range_pips(
                    ticks, self.settings.vol_candle_timeframe_minutes, self.pip_size,
                    point_size=self.point_size,
                )
            else:
                # zero-strided view, not n float64 zeros - see the reference
                # engine's _prepare_run (1.5GB per engine on 186M-tick windows)
                bar_range_pips = np.broadcast_to(np.float64(0.0), n)

        if self.schedule is not None:
            # A fresh cursor is rebuilt EVERY call, resume included: self.
            # schedule is never checkpoint-restored (see engine/checkpoint.
            # py's _RESET_ON_RESUME) precisely so a resumed continuation
            # gets ITS OWN period's final_stop_trading, not the old
            # checkpointed one's - a stale cursor bound to the old schedule
            # would silently reintroduce that staleness the moment a row
            # got re-applied.
            self._sched_cursor = self.schedule.make_cursor()
            if resume:
                # T-221 carry-over: when the caller seeded this engine from a
                # basket state (not a pickled checkpoint), the cursor's
                # ACCUMULATED position rides in that state - place the fresh
                # cursor there before deriving settings, or a landing
                # kill-switch row drops the geometry (ScheduleCursor.seed).
                # No-op for a checkpoint resume, which restores _sched_next_row
                # and gets the same answer from the line below.
                from .basket_state import seed_resume_cursor
                seed_resume_cursor(self, self._sched_cursor)
                # _sched_next_row/_sched_row_dirty were already correctly
                # restored by load_checkpoint() - re-derive settings at the
                # row already reached (not settings_for_index(-1), which
                # would be the native-EA-attach defaults a genuine resume
                # must NOT trade on - see _sync_schedule's dirty check
                # below, which relies on _sched_row_dirty staying False
                # here to leave this value alone on the first tick).
                self.settings = self._sched_cursor.settings_for_index(self._sched_next_row - 1)
            else:
                self.settings = self._sched_cursor.settings_for_index(-1)
                self._sched_next_row = 0
                self._sched_row_dirty = True  # force the first post-tick sync to apply
        self._daily_cross_key = None  # lazy cache for _daily_close_idx
        # T-221: the tape's last tick - the timestamp a carry-over export
        # needs (this path keeps no _rt_times; see _prepare_run's twin).
        self._last_tick_time = times[-1] if n else None

        # segment-based floating curve for this run (speed step 2B) - the
        # times/close-price views are retained for later evaluation.
        # collect_float_curve=False now honestly means NO curve here too
        # (2026-07-10, бенчмарк XAUUSD: принудительные сегменты на плотных
        # прогонах стоили гигабайты RSS и ~10% CPU при том, что батчи
        # сверки/бенчи кривую не читают) - consumers guard on None
        self._float_segments = (FloatingSegments(self.contract_size, self.is_buy)
                                if self._collect_float_curve else None)
        self._float_mat = None
        self._curve_times = times
        self._curve_prices = bids if self.is_buy else asks

        # per-chunk price extremes (speed step 2A): computed once, they let
        # the interval walk locate the first TP/add crossing by skipping
        # whole _CHUNK-tick blocks that cannot contain one. Only bid-max
        # and ask-min are ever needed: buy TP = first bid >= tp, sell TP =
        # first ask <= tp, buy add = first (last - ask) >= step, sell add
        # = first (bid - last) >= step.
        if n:
            chunk_starts = np.arange(0, n, _CHUNK)
            chunk_bid_max = np.maximum.reduceat(bids, chunk_starts)
            chunk_ask_min = np.minimum.reduceat(asks, chunk_starts)
        else:
            chunk_bid_max = chunk_ask_min = np.empty(0)
        if self.is_buy:
            close_prices, close_ext = bids, chunk_bid_max
            open_prices, open_ext = asks, chunk_ask_min
        else:
            close_prices, close_ext = asks, chunk_ask_min
            open_prices, open_ext = bids, chunk_bid_max
        # the pending-mode skip needs the OTHER two extremes as well (rung
        # fills and fuse-SL touches run against the opposite direction) -
        # computed lazily on the first live ladder, never for clean passes
        chunk_ask_max = chunk_bid_min = None
        # T-242: the money STOP (X < 0) searches the close side against the
        # OPPOSITE extreme, and the event walk below has no lazy path of its
        # own - so build the pair eagerly when, and only when, the stop is
        # armed (one reduceat each, once per run). money_ext then feeds every
        # money crossing search; for X >= 0 it IS close_ext, so the take path
        # and the lever-off path are untouched.
        if self.settings.close_basket_at_floating_money < 0.0:
            if n:
                chunk_ask_max = np.maximum.reduceat(asks, chunk_starts)
                chunk_bid_min = np.minimum.reduceat(bids, chunk_starts)
            else:
                chunk_ask_max = chunk_bid_min = np.empty(0)
        money_dir_buy = self._money_close_dir_buy()
        if self.is_buy:
            money_ext = chunk_bid_max if money_dir_buy else chunk_bid_min
        else:
            money_ext = chunk_ask_max if money_dir_buy else chunk_ask_min

        i = 0
        # T-221: a continuation's first tick is compared against the PREVIOUS
        # run's last tick (a daily-close crossing in the gap between the two
        # tapes belongs to this run), not against itself. Off by default -
        # close_all_orders_daily_time is None in every current config.
        _rprev = getattr(self, "_resume_prev_time", None) if resume else None
        prev_time = _rprev if _rprev is not None else times[0]
        processed_any = False  # tick 0 trades on input defaults (base settings)
        self._record_margin(times[0])  # anchors margin_curve at 0 before any position opens

        while i < n:
            self._sync_schedule(prev_time if processed_any else None)
            processed_any = True

            if self._pending_machinery_live():
                # a live op_stop ladder (or a fuse-bracketed order) switches
                # BOTH engines onto the shared per-tick step for VISITED
                # ticks; provably-inert stretches between them are skipped
                # by _pending_skip_candidate (the 2026-08-02 op_stop wall
                # fix - a hanging ladder used to force literal per-tick
                # stepping for its whole lifetime)
                boundary = min(self._schedule_change_idx(times, prev_time, n), n)
                if boundary > i + 1:
                    if chunk_ask_max is None and n:
                        chunk_ask_max = np.maximum.reduceat(asks, chunk_starts)
                        chunk_bid_min = np.minimum.reduceat(bids, chunk_starts)
                    j = self._pending_skip_candidate(
                        times, bids, asks, i, boundary,
                        chunk_bid_max, chunk_bid_min, chunk_ask_max, chunk_ask_min)
                    if j > i:
                        self._pending_fast_forward(times, bids, asks, spread_points, i, j)
                        if j >= boundary:
                            # no event before the boundary: the boundary tick
                            # re-enters the outer loop (schedule row applies
                            # via _sync_schedule), or the run is over
                            prev_time = times[min(j, n) - 1]
                            i = j
                            continue
                        i = j
                i = self._pending_mode_step(times, bids, asks, spread_points, bar_range_pips, i, n)
                prev_time = times[min(i, n) - 1]
                continue

            if self.orders and gating.should_force_close_daily(self.settings, prev_time, times[i]):
                if self._trade_session_closed(times[i]):
                    # T82: venue refuses the forced close in the break;
                    # prev_time is deliberately NOT advanced so the crossing
                    # is still pending on the next tick (reference engine
                    # does the same by returning without touching it).
                    self._deny("daily_market_closed")
                    self._record_floating_pnl_range(times, bids, asks, i, i + 1)
                    i += 1
                    continue
                close_price = bids[i] if self.is_buy else asks[i]
                self._record_floating_pnl_range(times, bids, asks, i, i + 1)
                self.cycles.append(self._close_all(times[i], close_price, reason="daily"))
                self._record_margin(times[i])
                prev_time = times[i]
                i += 1
                continue

            if not self.orders:
                s = self.settings
                if not s.open_positions or not s.open_first_order:
                    # ADX kill-switch row while flat: the EA's
                    # is_can_open_order chain short-circuits at
                    # open_first_order BEFORE the spread/vol gates, so
                    # NOTHING (not even their cooldown timers) can change
                    # until the next schedule row takes effect - hop there
                    # in one step instead of iterating every tick (flat
                    # stretches dominated the 2026-07-08 profile). One row
                    # per hop, so the cursor still applies every row that
                    # had ticks under it (bridge_replay chains partial rows
                    # through hours it traded).
                    nxt = min(max(self._schedule_change_idx(times, prev_time, n), i + 1), n)
                    self._record_floating_pnl_range(times, bids, asks, i, nxt)
                    prev_time = times[nxt - 1]
                    i = nxt
                    continue
                if not gating.is_within_final_grid_date(s, times[i]):
                    # FinalGridDate passed while flat: no first order can
                    # ever open again (adds/TPs need open orders), so the
                    # rest of the pass is a guaranteed no-op - the EA's own
                    # TesterStop() fires here too once both sides are flat
                    self._record_floating_pnl_range(times, bids, asks, i, n)
                    i = n
                    continue
                price = asks[i] if self.is_buy else bids[i]
                if self._can_open_first_order(times[i], spread_points[i],
                                              bar_range_pips[i], price):
                    self._record_floating_pnl_range(times, bids, asks, i, i + 1)
                    self._open_first_order(times[i], price)
                    self._record_margin(times[i])
                else:
                    self._record_floating_pnl_range(times, bids, asks, i, i + 1)
                prev_time = times[i]
                i += 1
                continue

            # --- event-driven interval walk (speed step 2A) ---------------
            # Interval boundary = ONLY a schedule-row change or a daily-close
            # crossing. ct deadlines used to bound intervals too, which
            # fragmented a pass into one outer iteration per 90s of open
            # basket - they are now fired in-place inside the walk (see the
            # ct comment below), and the first TP/add crossing is located
            # via the per-chunk price extremes instead of full-slice masks.
            boundary = min(
                self._schedule_change_idx(times, prev_time, n),
                self._daily_close_idx(times, i, n),
                n,
            )

            # T-151: while the money-close lever is armed AND swap accrues,
            # midnight moves the trigger price - cap the interval at the next
            # calendar-day boundary so the trigger stays constant within it
            # (the boundary tick re-enters as a fresh interval and recomputes;
            # ~1 extra outer iteration per day, only with the lever on).
            money_thr = self._money_close_trigger(times[i])
            if money_thr is not None and self.swap_settings is not None:
                day_next = (times[i].astype("datetime64[D]")
                            + np.timedelta64(1, "D")).astype("datetime64[ns]")
                boundary = min(boundary, int(times.searchsorted(day_next, side="left")))

            # T-415: со взведённым рычагом линия безубытка ЕДЕТ САМА - в
            # каждую полночь, когда начисляется своп. Шапка этого файла
            # утверждает обратное ("TP genuinely does not move on its own
            # between events"), и утверждение остаётся верным ровно потому,
            # что интервал здесь обрезается границей суток: внутри интервала
            # член постоянен. Обрезать обязательно ДО расчёта tp ниже.
            if self.orders and self._noloss_swap_on() and self.swap_settings is not None:
                self._update_tp_swap(times[i])
                day_next = (times[i].astype("datetime64[D]")
                            + np.timedelta64(1, "D")).astype("datetime64[ns]")
                boundary = min(boundary, int(times.searchsorted(day_next, side="left")))

            # T-351: the floating curve is recorded in RANGES here, while
            # the reference loop appends one point per tick BEFORE it acts.
            # A partial exit mutates the basket in the middle of an interval
            # without ending it, so the range cursor has to be able to run
            # ahead of the interval cursor: rec_i is where the not-yet-
            # recorded stretch starts, i stays the interval start. They are
            # equal on every path that has no drain in it.
            rec_i = i
            pe_next = self._pe_candidate(times, i, boundary)
            # T-514: the risk-off FLATTEN candidate - the first tick at which
            # "gate on AND book heavy" can be true for a side in mode F (the
            # side's drain, mode H, is folded into pe_next above). The book is
            # fixed inside the interval, so this is either the interval's own
            # first tick or the first tick of the next gate window; boundary
            # when it cannot happen in this interval or the lever is off.
            rf_next = self._riskoff_candidate(times, i, boundary, False)
            reference_price = bids[i] if self.is_buy else asks[i]
            tp = self._tp_price(reference_price)
            tp_next = _first_tp_cross(close_prices, close_ext, i, boundary, tp, self.is_buy)
            # T-151 money-close crossing - same close-side form as the TP
            # (T-242: money_ext/money_dir_buy, which flip for a STOP)
            if money_thr is not None:
                money_next = _first_tp_cross(
                    close_prices, money_ext, i, boundary, money_thr, money_dir_buy)
            else:
                money_next = boundary

            if len(self.orders) < self.settings.max_open_orders:
                # DISTANCE >= step, the EA's own comparison (is_can_add_order
                # -> get_distance), NOT open_side vs a precomputed
                # anchor+step threshold: the two float paths round
                # differently on exact-touch ticks (dda15b8f lvl-11: real
                # skipped the 1.11380 touch because 1.11380-1.11110 =
                # 0.0026999..., the threshold form fired on it) -
                # _first_add_cross applies the same distance form to the
                # chunk extremes AND the in-chunk masks, so slow==fast
                # stays bit-exact.
                # T-351: identities while the partial exit is off - see the
                # reference loop's twin of these two lines
                last_price = self._partial_exit_anchor(self.orders[-1].open_price)
                step = self._add_step(
                    self._pips_to_price(tiers.grid_step_pips(
                        self.settings, self._partial_exit_level(len(self.orders) + 1))))
                lvl_memo = [-1, None]
                lvl_next = _first_add_cross(
                    open_prices, open_ext, i, boundary, last_price, step, self.is_buy, lvl_memo)
            else:
                last_price = step = 0.0
                lvl_memo = None
                lvl_next = boundary

            # ct deadlines: the slow engine reaches _maybe_apply_ct_timer on
            # every tick where neither a TP nor an add resolved, but the
            # call only DOES anything at deadline ticks (elapsed >= timing),
            # at the once-per-run first-tick check, and at the reset-init -
            # so only those ticks need visiting. An overdue deadline (the
            # timer ran out during an action jump that didn't reset it)
            # fires at the current tick, exactly like the slow engine firing
            # on the first no-action tick it processes past the deadline.
            timing = self.settings.take_profit_control_timing
            if timing == 0:
                ct_next = n + 1  # sentinel: no ct deadline can ever land
                ct_td = None
            else:
                ct_td = np.timedelta64(int(timing), "s")
                if self._ct_first_tick_pending or self._ct_last_reset_time is None:
                    ct_next = i
                else:
                    # EA timer semantics: the deadline anchors at the reset
                    # tick's WHOLE second (timer_t stores TimeCurrent(), which
                    # truncates milliseconds) - matches the slow engine's
                    # integer-second comparison in _maybe_apply_ct_timer
                    ct_reset_sec = self._ct_last_reset_time.astype("datetime64[s]").astype("datetime64[ns]")
                    ct_next = max(i, int(times.searchsorted(ct_reset_sec + ct_td, side="left")))
            # the override decision (profit_on_tp < 0) is price-independent
            # and depends only on the basket/pendings/settings - all static
            # until the next mutation or row change, i.e. for the rest of
            # this walk. Once ONE genuine evaluation confirms "no toggle",
            # every later deadline collapses to the EA's timer reset - which
            # is anchored to the deadline TICK's own time, not to a 90s
            # grid, so the chain below reproduces the EA's deadline drift
            # bit-exactly (the reset time survives into the next interval).
            ct_chain = False

            # T-134 decay deadline for this interval. Fires at most once per
            # basket (the flag is monotonic while orders live), so a sentinel
            # after the fire is enough; a new basket re-enters the interval
            # walk and recomputes.
            decay_dl = self._decay_deadline()
            if decay_dl is None or self._decay_active:
                decay_next = n + 1
            else:
                decay_next = max(i, int(times.searchsorted(decay_dl, side="left")))

            # T-613 stage A: the conditional tier gate's deadline, the same
            # sentinel shape as the decay deadline above.
            age_dl = self._age_tier_deadline()
            if age_dl is None or self._age_tier_active:
                age_next = n + 1
            else:
                age_next = max(i, int(times.searchsorted(age_dl, side="left")))

            while True:
                e = min(tp_next, money_next, lvl_next, pe_next, rf_next, boundary)

                # T-134: fire the decay deadline in CHRONOLOGICAL order with
                # the ct chain - decay wins a same-tick tie, because the slow
                # loop flips it BEFORE the hit check on that very tick. For
                # the same reason the deadline tick itself is evaluated
                # against the DECAYED line: the re-search is INCLUSIVE of
                # decay_next, unlike ct's next-tick semantics (line ~794).
                # decay_next < boundary: a deadline at/after the interval end
                # belongs to the NEXT interval (recomputed on re-entry), and
                # guards times[decay_next] from running off the array.
                if decay_next < boundary and decay_next <= e and decay_next <= ct_next:
                    ver = self._basket_ver
                    self._update_decay(times[decay_next])
                    d_i = decay_next
                    decay_next = n + 1
                    if self._basket_ver != ver:
                        tp = self._tp_price(reference_price)
                        tp_next = _first_tp_cross(
                            close_prices, close_ext, d_i, boundary, tp, self.is_buy)
                    continue

                # T-613 stage A: fire the age-tier gate in chronological order,
                # the same tie rule as decay (the slow loop flips it BEFORE the
                # hit check on that very tick).
                if age_next < boundary and age_next <= e and age_next <= ct_next:
                    ver = self._basket_ver
                    self._update_age_tier(times[age_next])
                    a_i = age_next
                    age_next = n + 1
                    if self._basket_ver != ver:
                        tp = self._tp_price(reference_price)
                        tp_next = _first_tp_cross(
                            close_prices, close_ext, a_i, boundary, tp, self.is_buy)
                    continue

                # fire every ct deadline strictly before the next trigger
                # tick (a deadline ON a trigger tick loses to the trigger -
                # ct is the no-action fall-through; if the trigger turns
                # out gate-blocked, the deadline is caught on the next pass
                # of this loop, same tick, same order as the slow engine)
                # `if ... continue` вместо while (T-134): цикл обязан после
                # КАЖДОГО дедлайна вернуться на верх и перепроверить порядок
                # с decay_next - while уходил за декей-дедлайн, не оглядываясь,
                # и триггер на e обрабатывался недекеенной линией.
                if ct_next < e:
                    t_d = times[ct_next]
                    if ct_chain:
                        self._ct_last_reset_time = t_d
                    else:
                        was_init = (not self._ct_first_tick_pending
                                    and self._ct_last_reset_time is None)
                        ver = self._basket_ver
                        self._maybe_apply_ct_timer(t_d)
                        if self._basket_ver != ver:
                            # override toggled -> the TP line moved; ticks
                            # from the next one on see the new line (the
                            # deadline tick itself was already evaluated
                            # against the old one)
                            tp = self._tp_price(reference_price)
                            tp_next = _first_tp_cross(
                                close_prices, close_ext, ct_next + 1, boundary, tp, self.is_buy)
                        elif not was_init:
                            ct_chain = True
                    # same EA whole-second anchoring as the interval entry above
                    t_d_sec = t_d.astype("datetime64[s]").astype("datetime64[ns]")
                    ct_next = int(times.searchsorted(t_d_sec + ct_td, side="left"))
                    continue

                if e >= boundary:
                    # no trigger before the boundary - stop AT the boundary
                    # tick instead of consuming it: the next outer iteration
                    # re-enters with it as a fresh interval start, so its
                    # TP/level triggers are evaluated like the reference
                    # engine does; a schedule change gets picked up by
                    # _sync_schedule() (the boundary tick is the first one
                    # TRADING the new row), a daily-close crossing by the
                    # should_force_close_daily() check at the loop top.
                    if boundary >= n:
                        self._record_floating_pnl_range(times, bids, asks, rec_i, n)
                        i = n
                    else:
                        self._record_floating_pnl_range(times, bids, asks, rec_i, boundary)
                        prev_time = times[boundary - 1]
                        i = boundary
                    break

                # T-151: money close wins a same-tick tie with the TP - the
                # slow loop decides it BEFORE _tp_and_hit on the very tick.
                if money_next == e and self._trade_session_closed(times[e]):
                    # venue rejects the market close in the trade break -
                    # same shape as the TP's [Market closed] branch below
                    self._deny("money_market_closed")
                    money_next = _first_tp_cross(
                        close_prices, money_ext, e + 1, boundary, money_thr, money_dir_buy)
                    continue

                if money_next == e:
                    # close at the crossing tick's own market price, no delay
                    # model and no same-tick reopen - a module close, same
                    # semantics as the depth close (nevod-only lever)
                    self._record_floating_pnl_range(times, bids, asks, rec_i, e + 1)
                    self.cycles.append(self._close_all(
                        times[e], bids[e] if self.is_buy else asks[e],
                        reason="basket_money"))
                    self._record_margin(times[e])
                    prev_time = times[e]
                    i = e + 1
                    break

                if pe_next == e:
                    # T-351: the partial exit, in the reference loop's slot -
                    # after the money close, before the take. It does NOT end
                    # the interval: the reference loop carries the same tick
                    # on to its take with the post-exit basket, so the walk
                    # records the floating up to and including e BEFORE the
                    # mutation (as the money and TP branches do), hands the
                    # range cursor over, and then re-derives every line the
                    # drain moved. The drain is a fixpoint, so pe_next can
                    # only come back as the age deadline or, when the trade
                    # break refused it, as the next tick.
                    self._record_floating_pnl_range(times, bids, asks, rec_i, e + 1)
                    rec_i = e + 1
                    self._maybe_partial_exit(
                        times[e], bids[e] if self.is_buy else asks[e])
                    pe_next = self._pe_candidate(times, e + 1, boundary)
                    # T-514: this slot now also runs the risk-off DRAIN (mode
                    # H), and the T-351 drain can change a mode-F side's book
                    # too, so the flatten candidate is re-derived from e - the
                    # reference loop evaluates the flatten on THIS tick, after
                    # its take, with the post-drain basket.
                    rf_next = self._riskoff_candidate(times, e, boundary, False)
                    # T-514 (cloud review rv-engine-2, section 5 - REPRODUCED
                    # by an adversarial tape, CORE_LOG T-514 item 10): the ct
                    # shortcut is "the override decision is static between
                    # basket mutations" and a drain IS a basket mutation that
                    # does not end the interval. profit_on_tp is a function of
                    # the knees that are left (tp_avg with a negative tier
                    # correction flips its sign between eight knees and
                    # three), so after a drain the next deadline must be a
                    # GENUINE evaluation again, as it is in the reference loop
                    # (_maybe_apply_ct_timer re-decides at every deadline).
                    # Without this line a drain that falls MID-interval - a
                    # risk-off window start, the T-351 age deadline - leaves the
                    # walk on a stale override: 60 of 75 scenarios part from the
                    # reference. One extra evaluation is a no-op when nothing
                    # toggles - the shortcut then re-arms itself.
                    ct_chain = False
                    tp = self._tp_price(reference_price)
                    tp_next = _first_tp_cross(
                        close_prices, close_ext, e, boundary, tp, self.is_buy)
                    if money_thr is not None:
                        # the money trigger is a function of the BASKET
                        # (costs included), so the drain moved it too; this
                        # tick's money close was already decided above, hence
                        # the search starts at e + 1
                        money_thr = self._money_close_trigger(times[e])
                        if money_thr is None:
                            money_next = boundary
                        else:
                            money_next = _first_tp_cross(
                                close_prices, money_ext, e + 1, boundary,
                                money_thr, money_dir_buy)
                    if len(self.orders) < self.settings.max_open_orders:
                        last_price = self._partial_exit_anchor(
                            self.orders[-1].open_price)
                        step = self._add_step(
                            self._pips_to_price(tiers.grid_step_pips(
                                self.settings,
                                self._partial_exit_level(len(self.orders) + 1))))
                        lvl_memo = [-1, None]
                        lvl_next = _first_add_cross(
                            open_prices, open_ext, e, boundary, last_price,
                            step, self.is_buy, lvl_memo)
                    else:
                        last_price = step = 0.0
                        lvl_memo = None
                        lvl_next = boundary
                    continue

                if tp_next == e and self._trade_session_closed(times[e]):
                    # T82: the VENUE rejects the close inside the symbol's
                    # trade break ([Market closed]); the EA retries every
                    # tick. Mirrors the reference engine's `hit_tp = False`
                    # exactly - the cross is not a trigger on this tick, so
                    # the ct deadline at e still fires on the next pass of
                    # this loop and the next crossing is re-searched, the
                    # same shape as the gate-blocked add below.
                    self._deny("tp_market_closed")
                    tp_next = _first_tp_cross(
                        close_prices, close_ext, e + 1, boundary, tp, self.is_buy)
                    continue

                if tp_next == e:
                    # TP wins a same-tick tie with an add candidate (the EA
                    # checks it first), and closing isn't gated by
                    # is_can_open_order() in the real EA - always accept a
                    # TP-cross trigger as-is. Fill at the crossing tick's
                    # market price (see the reference engine's hit_tp branch
                    # for why NOT at the TP price).
                    self._record_floating_pnl_range(times, bids, asks, rec_i, e + 1)
                    fill_idx = self.delay_model.advance(times, e)
                    fill_price = bids[fill_idx] if self.is_buy else asks[fill_idx]
                    self.cycles.append(self._close_all(
                        times[fill_idx], fill_price,
                        reason="ct_noloss" if self._ct_override_active else "tp"))
                    self._record_margin(times[fill_idx])
                    # server TP executes before the EA's OnTick - the next
                    # cycle's knee 1 can open on the close tick itself (see
                    # the reference engine's _reopen_after_tp_close)
                    if self._reopen_after_tp_close(fill_idx, times, bids, asks, spread_points, bar_range_pips):
                        self._record_margin(times[fill_idx])
                    prev_time = times[fill_idx]
                    i = fill_idx + 1
                    break

                if rf_next == e:
                    # T-514: the risk-off FLATTEN, in the reference loop's slot
                    # - AFTER the take (the branch above breaks first on a
                    # same-tick tie, and a take the trade break refused falls
                    # through to here exactly as the reference loop's
                    # hit_tp = False does) and before the add block. Every
                    # path out of this branch continues or breaks: the add
                    # branch below assumes e is an add candidate, so a trigger
                    # tick that did not fire (the trade break refused it, or a
                    # window start that fell outside every window) must move
                    # the candidate past e instead of falling through.
                    #
                    # The floating is recorded up to and including e BEFORE the
                    # action, as the money/TP/drain branches do - the reference
                    # loop records a tick's floating before acting on it. The
                    # method owns the arming test, the trade-break refusal (and
                    # its gate_denials count) and the close itself, so slow and
                    # fast cannot disagree on any of them.
                    self._record_floating_pnl_range(times, bids, asks, rec_i, e + 1)
                    rec_i = e + 1
                    if self._maybe_riskoff_flatten(
                            times[e], bids[e] if self.is_buy else asks[e]):
                        # a module close: the market price of tick e, no delay
                        # model, no same-tick reopen - the next tick's ordinary
                        # flat-side flow restarts the grid
                        prev_time = times[e]
                        i = e + 1
                        break
                    rf_next = self._riskoff_candidate(times, e + 1, boundary, False)
                    continue

                if self._can_add_level(times[e], spread_points[e], bar_range_pips[e]):
                    self._record_floating_pnl_range(times, bids, asks, rec_i, e + 1)
                    fill_idx = self.delay_model.advance(times, e)
                    fill_open_side = asks[fill_idx] if self.is_buy else bids[fill_idx]
                    # one market order at the fill tick's market price,
                    # or the pending gap ladder when is_gap - same
                    # resolution as the reference engine
                    self._resolve_add_trigger(times[fill_idx], fill_open_side, spread_points[fill_idx])
                    if self.pending_stops:
                        tp_now = self._tp_price(bids[fill_idx] if self.is_buy else asks[fill_idx])
                        self._refresh_pending_brackets(tp_now, spread_points[fill_idx])
                    self._record_margin(times[fill_idx])
                    # Т80: the add may have taken this side's basket to knee
                    # k. Same helper, same moment as the reference engine -
                    # a fill is a state-transition point this loop stops at
                    # anyway, so the vectorized walk cannot sail past it.
                    self._maybe_close_by_depth(
                        times[fill_idx],
                        bids[fill_idx] if self.is_buy else asks[fill_idx])
                    prev_time = times[fill_idx]
                    i = fill_idx + 1
                    break

                # price crossed the level, but a gate (spread/vol/schedule/
                # min_time_step) blocked it right now - the slow engine
                # falls through to the ct check on this same tick (the
                # deadline loop above catches it on the next pass) and just
                # moves to the next tick, so find the next candidate, with
                # _can_add_level called at exactly the same ticks in the
                # same order (cooldown-tripping side effects preserved
                # tick-for-tick).
                lvl_next = _first_add_cross(
                    open_prices, open_ext, e + 1, boundary, last_price, step, self.is_buy, lvl_memo)

        still_open = self._open_cycle_snapshot(
            times[-1] if n else None,
            ((bids[-1] if self.is_buy else asks[-1]) if n else None),
        )
        if still_open is not None:
            self.cycles.append(still_open)

        if self._float_segments is not None:
            self._float_segments.finalize()
        return self.cycles
