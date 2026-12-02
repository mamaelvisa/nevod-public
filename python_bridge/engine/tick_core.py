"""TICK-mode grid engine - the trustworthy mode for actual fine-tuning per
the user's 2026-07-05 decision (BAR mode, core.py, is now a coarse pre-
filter only, not a source of real conclusions - see task #29/#32 notes).

Shares tiers.py/take_profit.py/orders.py with core.py (BAR mode) - only the
walk-forward loop and price-fill semantics differ:
- Every step is a real tick (bid/ask), not an OHLC bar, so there is no
  "which triggers first" ambiguity within a step - ticks are strictly
  ordered.
- Opens/closes/adds use the correct side of the spread: opening a buy (or
  closing a sell) pays ask; opening a sell (or closing a buy) receives bid.
- Both realism knobs from fills.py apply here: pad_spread() should be
  applied to the tick DataFrame before calling run(), and ExecutionDelayModel
  is used internally to push every fill forward by a sampled delay instead
  of filling at the instant a trigger is detected.

op_stop gap-chain handling is a full port since 2026-07-08 (task #19): a
genuine is_gap() event places a ladder of PendingStop objects that live in
the market like the EA's BUY_STOP/SELL_STOP pendings (anchored to an
adjusted price pulled min-distance back from the market, capped by
GapMaxStopOrders, shifted whole so the last rung sits exactly on the
anchor), fills them by price touch (at the rung's price, or the tick's
price when a jump gapped past - the tester's own behavior), re-aligns the
remaining rungs after every fill, feeds them into the iterative basket-TP
fixed point (take_profit.basket_tp_price), and brackets beyond-the-TP-line
rungs with the EA's tight "fuse" TP/SL. While any pending or fuse-bracketed
order is live, BOTH engines run the shared per-tick _pending_mode_step() -
gaps are rare and short-lived, so the vectorized fast path loses nothing
measurable and the two engines stay identical by construction.

Deliberately not simulated (tester-irrelevant): the _last_not_open_order_
stop retry (no requotes/no-money rejections in the tester), trade_mode
transitions, freeze_level (0 on this broker's EURUSD, like STOPS_LEVEL -
see _min_distance_from_market and ENGINE_PARITY.md section 8.1/task #18).
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import candle, gating, riskoff, tiers
from .costs import CommissionSettings, SwapSettings, commission_usd, order_cost_usd, swap_usd, swap_usd_by_night
from .curves import CurveBuffer
from .derived_prep import MinuteKeys, shared_bar_range_pips
from .fills import ExecutionDelayModel
from .hedged_margin import hedged_used_margin
from .orders import GridCycleResult, Order, PendingStop
from .settings import EngineSettings
from .mql_math import normalize_double
from .take_profit import BasketEntry, basket_tp_price

# Diagnostic only (core bug-hunt #108): when NEVOD_LADDER_TRACE names a file,
# every op_stop ladder build and every pending re-alignment is appended to it
# in the same shape the EA logs them (SRC_HANDLER_BASE_DETECT_GAP /
# SHOW_CALC_STOP_ORDER / SHOW_ALIGMENT_STOP_ORDER), so a python run can be
# diffed line-for-line against a real MT5 agent log. Off (None) by default -
# a single module-level check, no cost on the hot path.
_LADDER_TRACE_PATH = os.environ.get("NEVOD_LADDER_TRACE") or None

# Diagnostic only (core bug-hunt #108 follow-up): NEVOD_GATE_STATS names a
# file that each engine appends its own is_spred_valid()/is_vol_valid() TRIP
# counts to at the end of a run. The EA prints one line per trip ("Спред NNN
# выше разрешенного MM. Пауза ..."), so a stored agent log gives the same
# number on the MT5 side and the two are directly comparable - the check that
# matters now that the .set's real MaxSpread finally reaches the engine and
# the gate is active for the first time.
_GATE_STATS_PATH = os.environ.get("NEVOD_GATE_STATS") or None

# Diagnostic only: NEVOD_BASKET_TRACE dumps every basket close with its full
# composition (each open order and each live pending rung) plus the weighted
# average and the take_proffit actually in force. Built for the basket-level
# py-vs-MT5 diff (scripts/basket_diff.py), where the question is never "what
# is the profit" but "which knees was this basket holding, and at what TP".
_BASKET_TRACE_PATH = os.environ.get("NEVOD_BASKET_TRACE") or None

# Diagnostic only: NEVOD_CANDLE_TRACE logs every first-order candle-filter
# EVALUATION - verdict, which check failed, the measured merged-candle size
# and the resulting skip_candles sleep deadline. The EA logs its own
# rejections ("Размер свечей 426 больше допустимого значения 260"), so the
# two streams diff directly against a stored agent log.
_CANDLE_TRACE_PATH = os.environ.get("NEVOD_CANDLE_TRACE") or None

# Diagnostic only: NEVOD_GUARD_TRACE records every NEW MAXIMUM of the account
# guard's own drawdown measure (-profit_clear = -(price + commission + swap),
# core #108 UPDATE 32). The EA prints the value it fires on, so this answers
# the guard-cliff question directly - how close python got to the threshold,
# at which tick, and with how much volume open on each side.
_GUARD_TRACE_PATH = os.environ.get("NEVOD_GUARD_TRACE") or None
_guard_peak = [float("-inf")]

# EXPERIMENT flag (core #108 UPDATE 39, default OFF): NEVOD_INRUN_CONV_FACTOR=1
# marks the IN-RUN free-margin gate (and the balance-scaled-lot equity read)
# at the day's conversion rate, like the guard/stop-out marks (UPDATE 36/37).
# This one ALTERS TRADING - rung placement near margin exhaustion - so it is
# env-gated for a fleet A/B and must NOT be defaulted on without one. The
# post-hoc detector and guards are NOT affected by this flag (they have their
# own, already-adopted scaling).
_INRUN_CONV = os.environ.get("NEVOD_INRUN_CONV_FACTOR") == "1"

# EXPERIMENT flag (core #108 UPDATE 41, default OFF): NEVOD_TOUCH_EPS=1 makes
# the ADD gate treat an exact decimal touch as a fill (compare against
# step - point/2) - see TickGridEngine._add_step for the probe evidence.
_TOUCH_EPS = os.environ.get("NEVOD_TOUCH_EPS") == "1"

# Diagnostic only (core #108 UPDATE 13): NEVOD_COOLDOWN_TRACE logs every ARM
# of the spread/vol cooldown timers - the arming tick, the measured value and
# threshold in POINTS (the units the EA prints), the pause length and the
# resulting deadline. The EA logs exactly these and only these ("Спред 203
# выше разрешенного 60. Пауза 30 сек, до 2024.07.01 00:15:31."; "Размер свечи
# 35.000000 выше разрешенного 20. Пауза 120 сек, до ..."), and logs nothing
# while a pause merely blocks - so the two streams pair 1:1 on the arm.
# What the pairing answers: not "how often did each gate trip" (UPDATE 7's
# mistake) but "did python arm the SAME pause at the SAME second", which is
# what decides which tick the chain finally releases on.
_COOLDOWN_TRACE_PATH = os.environ.get("NEVOD_COOLDOWN_TRACE") or None


# Diagnostic only (core #108 UPDATE 13's own NEXT): NEVOD_ADDGATE_TRACE logs
# the ADD gate's own evaluation on every tick - order count, the deepest
# anchor, distance vs step, and the verdict (which is either "added", the
# _deny key of whichever sub-gate refused, or no_distance). It answers the
# one question a cooldown diff cannot: whether python's side even REACHED
# is_vol_valid on a tick where the EA armed a pause, since is_can_add_order's
# `distance >= step` (logic_handler.mqh:828) is evaluated BEFORE it.
# A WINDOW IS MANDATORY - this fires per tick, and a year is ~40M of them.
_ADDGATE_TRACE_PATH = os.environ.get("NEVOD_ADDGATE_TRACE") or None
_ADDGATE_LO = _ADDGATE_HI = None
if _ADDGATE_TRACE_PATH:
    _win = os.environ.get("NEVOD_ADDGATE_WINDOW") or ""
    if _win.count(",") != 1:
        raise RuntimeError(
            "NEVOD_ADDGATE_TRACE needs NEVOD_ADDGATE_WINDOW='<iso_from>,<iso_to>' "
            "(e.g. 2024-08-05T08:40,2024-08-05T10:15) - per-tick tracing over a "
            "whole run would write tens of millions of lines")
    _lo, _hi = _win.split(",")
    _ADDGATE_LO = np.datetime64(_lo.strip(), "ns")
    _ADDGATE_HI = np.datetime64(_hi.strip(), "ns")


# T-351: EVERY per-basket attribute of the partial-exit lever, in ONE tuple.
# The consumers are the constructor, the reset at basket birth and the
# carry-over pair in engine.basket_state - none of them keeps its own list.
# That is the whole point: a hand-written key list in export_side_state is
# precisely what loses a lever silently across a fold boundary, and
# tests.test_t351_partial_exit asserts this tuple equals the set of
# partial-exit attributes a FRESH engine actually carries, so a sixth field
# cannot be added without the carry-over learning about it.
PARTIAL_EXIT_STATE_INIT = (
    ("_partial_exit_count", 0),
    ("_partial_exit_last_time", None),
    ("_partial_exit_floor_price", None),
    ("_partial_exit_floor_lvl", 0),
)
PARTIAL_EXIT_STATE_FIELDS = tuple(name for name, _v in PARTIAL_EXIT_STATE_INIT)


def _addgate_on(time) -> bool:
    """Cheap per-tick guard - two datetime64 comparisons, no allocation."""
    return _ADDGATE_TRACE_PATH is not None and _ADDGATE_LO <= time <= _ADDGATE_HI


# T-223: the spread_prep key of a side whose pad AND force are both off -
# it read the raw tape, so every such side is interchangeable. Any side that
# actually went through the pad/force pipeline gets a ("pad", ...) tuple
# instead (TickGridEngine._spread_prep_key).
_SPREAD_PREP_RAW = ("raw",)


def _cooldown_trace(gate: str, is_buy: bool, time, value_points: float,
                    thr_points: float, timing: int, until) -> None:
    with open(_COOLDOWN_TRACE_PATH, "a", encoding="utf-8") as fh:
        fh.write(f"{time} {gate} {'BUY ' if is_buy else 'SELL'} "
                 f"value={value_points:g} thr={thr_points:g} "
                 f"timing={timing} until={until}\n")


def _ladder_trace(line: str) -> None:
    with open(_LADDER_TRACE_PATH, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


@dataclass
class AccountGuards:
    """The EA's ACCOUNT-level protections (entry_point.mqh tick_handler,
    283-361) - they read BOTH sides' combined floating P&L, so they only
    exist in run_interleaved() (task #7, 2026-07-09). All thresholds
    default 0 = disabled, matching the EA's shipped .set.

    Definitions (layer_account.mqh): profit_clear = combined net floating
    of open positions; drawdown_currency = -profit_clear;
    drawdown_percent = -profit_clear / (balance/100), balance = deposit +
    realized. profit_clear = get_profit_in_currency + commission + swap
    (order.mqh:99): the guard drawdown now marks the OPEN positions' accrued
    swap + commission (FIXED core #108 UPDATE 32). tick_prelude and
    portfolio._guard_block add _accrued_open_costs(t); the fast driver's
    _GuardWalk folds the same accrued into its affine const and caps its
    crossing searches at each calendar-day boundary (swap steps per rollover),
    kept bit-identical to the slow driver by
    test_guard_money_over_swap_rollovers_matches.

    - close_all_by_*: close BOTH baskets at market the tick a threshold
      trips (EA: mark_close_all_orders with a zero timer - the module
      close runs within the same tick's handlers). If drawdown-triggered
      and close_all_by_drawdown_stop_trade, opens are blocked PERMANENTLY
      (the EA's _is_block_work is never cleared by reset_vars).
    - stop_trade_by_drawdown_{percent,money}: hysteresis latch
      (entry_point.mqh:439-501): enters at >= ON, keeps blocking while
      >= OFF, releases below OFF. Each tick only the WORSE side (lower
      floating) is blocked from opening (first orders AND adds).
    - no1order_by_drawdown_percent: blocks FIRST orders (not adds) while
      account dd% exceeds the threshold. NB: the _Off input has NO
      functional effect in the EA - the _drawdown_percent_block latch is
      written and logged but never read by any gate (logic_handler.mqh:
      869-886) - so none is modeled here either.
    - bite_by_drawdown_percent + bite_interval_sec: while dd% >= the
      threshold (and no close-all tripped), every interval the WORSE side
      closes the single order whose removal brings the remaining basket's
      lot-weighted average closest to the market (bite_worst_order,
      logic_handler.mqh:919-980)."""

    close_all_by_profit_percent: float = 0.0
    close_all_by_profit_money: float = 0.0
    close_all_by_drawdown_percent: float = 0.0
    close_all_by_drawdown_money: float = 0.0
    close_all_by_drawdown_stop_trade: bool = False
    stop_trade_by_drawdown_percent: float = 0.0
    stop_trade_by_drawdown_percent_off: float = 0.0
    stop_trade_by_drawdown_money: float = 0.0
    stop_trade_by_drawdown_money_off: float = 0.0
    no1order_by_drawdown_percent: float = 0.0
    bite_by_drawdown_percent: float = 0.0
    bite_interval_sec: int = 90


class GateTimers:
    """Cooldown deadlines for the is_spred_valid()/is_vol_valid() gates.

    In the EA these two timers are file-scope GLOBALS shared by the long and
    short logic_handlers (logic_handler.mqh:7-8): either side arming one
    blocks BOTH sides' next gate evaluation until it elapses, and whichever
    side evaluates first after expiry disposes it and re-checks fresh.
    Sequential per-side runs (the historical mode) give each engine its own
    private instance - behaviorally identical to the old per-engine
    attributes. run_interleaved() shares one instance across both sides,
    which is the EA-faithful model (the 2026-07-09 a49bc09e post-mortem: a
    9-pip knee-7 fill shift on the 2025-04-02 tariff night came exactly from
    this being per-side)."""

    __slots__ = ("spread_until", "vol_until")

    def __init__(self):
        self.spread_until = None
        self.vol_until = None


class TickGridEngine:
    def __init__(
        self,
        settings: EngineSettings,
        pip_size: float,
        contract_size: float,
        is_buy: bool,
        delay_model: ExecutionDelayModel | None = None,
        point_size: float | None = None,
        account_leverage: int = 500,
        schedule: "SettingsSchedule | None" = None,
        swap_settings: SwapSettings | None = None,
        commission_settings: CommissionSettings | None = None,
        first_order_bars: pd.DataFrame | None = None,
        shared_gates: "GateTimers | None" = None,
        margin_hedged: float | None = None,
        collect_float_curve: bool = True,
        start_time=None,
        trade_closed_windows: "list[tuple[int, int]] | None" = None,
    ):
        # swap_settings/commission_settings default to None (disabled) -
        # preserves every existing test/run's behavior exactly unless a
        # caller opts in. See engine/costs.py for the broker values
        # (BrokerR-ECN EURUSD spec, 2026-07-06) and why this was missing
        # before: take_profit.py's commission_and_swap_total parameter
        # existed but nothing ever called it with a nonzero value, and
        # _close_all() below never referenced cost at all.
        self.swap_settings = swap_settings
        self.commission_settings = commission_settings
        self.settings = settings
        self.pip_size = pip_size
        self.contract_size = contract_size
        self.is_buy = is_buy
        self.delay_model = delay_model or ExecutionDelayModel()
        # Optional supervisor/ADX-regime replay (engine/schedule.py) - when
        # set, self.settings gets swapped out as the tick loop crosses each
        # schedule row's time boundary (see run()'s _sync_schedule call),
        # instead of staying fixed at the constructor's `settings` for the
        # whole run. `settings` above is still used as the schedule's own
        # "base" (untouched-native-defaults) starting point when one is
        # supplied - see SettingsSchedule's docstring.
        self.schedule = schedule
        # MaxSpread is expressed in points, not pips (a point is 1/10th of a
        # pip on a 5-digit quote) - defaults to pip_size/10, the common case,
        # but pass explicitly for anything else (3-digit JPY pairs, etc.).
        self.point_size = point_size if point_size is not None else pip_size / 10.0
        # layer_account::bit_multiplier(): 10 on 3/5-digit symbols. The EA
        # stores every pip input PRE-multiplied into points (defines.mqh:
        # GridStep * bit_multiplier -> int) and converts to a price delta as
        # int_points * Point(). Doing pips * pip_size instead lands 1 ulp
        # LOW on ~20% of values (e.g. 14 pips: 0.0014 vs the EA's
        # 0.0014000000000000002) and flips >=-comparisons on exact-touch
        # ticks - so every pip->price conversion below goes through
        # _pips_to_price(), never pip_size (2026-07-08, dda15b8f lvl-11).
        self._bit_mult = max(1, int(round(self.pip_size / self.point_size)))
        self.account_leverage = account_leverage
        # SYMBOL_MARGIN_HEDGED: the per-lot contract the tester margins the
        # HEDGED (overlapping buy/sell) volume at. XAUUSD quotes 100 (= full
        # contract), EURUSD 50000 (= half) - broker facts, see SymbolSpec.
        # None/0 = margin the hedged volume like any other (contract_size).
        self.margin_hedged = margin_hedged if margin_hedged else contract_size
        self.orders: list[Order] = []
        # op_stop gap-ladder rungs, lvl-ascending (== depth order: deeper
        # rungs later, exactly like layer_order::get()'s price sort - see
        # module docstring). Empty except between a genuine gap event and
        # either every rung filling or the cycle closing.
        self.pending_stops: list[PendingStop] = []
        # Profit realized MID-cycle by fuse-bracketed orders closing on
        # their own (see PendingStop) - folded into the cycle's profit at
        # its close; count feeds the cycle's levels figure.
        self._fuse_realized = 0.0
        self._fuse_closed_count = 0
        # T-465: the per-deal twin of _fuse_realized (see _deal_rate_at below);
        # stays 0.0 while no deal rate is wired. None = UNKNOWN (a carry-over
        # state written without it) - that cycle then reports profit_deal=None.
        self._fuse_realized_deal = 0.0
        self._cycle_open_time = None
        self._fuse_alive = False
        # Т80 basket-depth trigger (settings.close_basket_at_level). Raised by
        # _note_depth_after_fill() the moment this side's basket reaches knee
        # k; each run() drains it at the same junction where it already
        # handles closes, because appending to self.cycles is run()'s job and
        # the two run()s differ. All three are inert while the field is 0.
        self._depth_close_due = False
        # Re-entry gate armed by such a close, on THIS side only (an engine
        # instance IS a side). None = not armed.
        self._depth_gate_price = None
        self._depth_gate_time = None
        # T-351: partial-exit state - how many drains this basket has had,
        # the age re-anchor, and the ladder high-water rung the drains
        # retired. Set through the one tuple, so the constructor and basket
        # birth cannot drift apart. Inert while the lever is off.
        self._reset_partial_exit_state()
        # T-514: selective risk-off - RUN COUNTERS ONLY, not trading state. The
        # predicate is a pure function of the book and the clock (no latch), so
        # nothing here has to be reset at basket birth or cross a fold boundary.
        # Deliberately not named _partial_exit_*: that prefix is the T-351 state
        # tuple (tests.test_t351_partial_exit asserts the two are the same set).
        # The ladder floor a drain needs IS shared with T-351 and lives in that
        # tuple, which is why a risk-off drain is carried over for free.
        self.riskoff_fired_flatten = 0
        self.riskoff_fired_drain = 0
        self.riskoff_drained_lots = 0.0
        self.riskoff_events = []
        # bumped on EVERY basket/settings/ct-override mutation - keys the
        # TP caches below (the basket TP is mathematically independent of
        # the current price: without_loss collapses to wavg + costs/lots,
        # tp_avg is a pure average - recomputing it every outer iteration
        # was ~30% of a run, py-spy 2026-07-08)
        self._basket_ver = 0
        # SEPARATE counter for the accrued-cost memo (T-052, 2026-08-15).
        # _basket_ver also bumps on every portfolio conversion re-mark,
        # which happens on 74-100% of a converted leg's ticks - and the
        # accrued cost does NOT depend on that re-mark: an entry
        # commission is charged at o.open_contract_size (the rate AT
        # ENTRY, stored per order) and a portfolio leg's swap is summed
        # by swap_usd_by_night at each ROLLOVER'S OWN rate. Sharing the
        # counter therefore threw the memo away for nothing, and
        # _rollover_weights re-walked every night since each order opened
        # - a cost proportional to the SUM OF ORDER AGES, paid per tick.
        # Measured: 69% of a 4-day portfolio run (646 s -> 203 s with cost
        # accrual off), and 687 s/Mtick on a converted leg against 90 on a
        # USD-profit one.
        # Bumped at every ORDER-SET change, including the TP-override flip
        # that does not touch the set - deliberately conservative: a missed
        # bump would change results, an extra one only costs one recompute.
        self._costs_ver = 0
        self._tp_ver = -1
        self._tp_val = 0.0
        self._stp_ver = -1
        self._stp_val = 0.0
        # "Invalid stops" TP-modify-rejection fallback state (task #105,
        # 2026-07-18) - see _settle_after_mutation()/_tp_and_hit()'s
        # docstrings. Deliberately NOT keyed off _basket_ver (that counter
        # also bumps on every portfolio conversion-feed re-mark for a
        # cross-pair leg - portfolio.py's _apply_conversion - which would
        # falsely mark the TP "fresh" on almost every tick and
        # over-suppress far beyond this one genuine edge case); instead
        # _settle_after_mutation() is called explicitly, once, at the
        # exact tick/price of the mutation itself.
        self._tp_invalid_stage = 0     # 0=idle, 2=armed, 1=detected (see _tp_and_hit)
        self._suppress_reopen_once = False
        # "Re-firing an unopened pending" fallback state (task #107,
        # 2026-07-18) - logic_handler.mqh:139-168's _last_not_open_order_stop.
        # Set to the ONE gap-ladder rung whose order_operation_process (a
        # real broker OrderSend of a pending stop) was refused - confirmed
        # firing for real via a margin refusal in scripts/_diag_xau6_
        # agentlog.log ("Не удалось выставить отложенный ордер №19... -
        # Следующая попытка будет на новом тике", XAUUSD nearing a stop-out).
        # See _service_pending_ladder_retry()'s docstring for the exact
        # retry/abandon semantics.
        self._pending_ladder_retry: PendingStop | None = None
        # Spread/vol cooldown deadlines live in a GateTimers object because
        # in the EA they are file-scope GLOBALS shared by the long and short
        # handlers (logic_handler.mqh:7-8). Sequential per-side runs keep a
        # private instance each (historical behavior); run_interleaved()
        # passes ONE instance to both sides.
        self._gates = shared_gates if shared_gates is not None else GateTimers()
        # is_ct_elapsed()'s _is_first_tick - see _maybe_apply_ct_timer
        self._ct_first_tick_pending = True
        # logic_handler.mqh's _last_order_stop_count (T-085): the number of
        # pending stops as of the LAST alignment. The EA's second alignment
        # call site (:226-234) is latched on it - the pending count must have
        # CHANGED since then, which is how the EA notices a rung filled at the
        # venue between its ticks. It lives on the side handler and survives
        # basket closes: reset_vars() (:1200) never touches it, so it belongs
        # to the ENGINE here and not to any per-cycle reset.
        self._last_order_stop_count = 0
        # Account-level guard state (task #7) - only ever set by
        # run_interleaved's per-tick account block; a sequential single-
        # side run leaves all of it at the "disabled" defaults, so its
        # behavior is bit-identical to before the guards existed.
        # _account_dd_percent: the EA's (1 - equity/balance)*100 snapshot.
        self._account_dd_percent = 0.0
        # is_drawdown_percent_block()'s threshold (driver copies it from
        # AccountGuards; 0 = off like the EA input default)
        self._no1order_by_drawdown_percent = 0.0
        # logic_handler._is_block_work: set when a drawdown close-all has
        # close_all_by_drawdown_stop_trade - PERMANENT (reset_vars never
        # clears it in the EA)
        self._is_block_work = False
        # logic_handler._is_block_work_by_stop_trade: re-marked every tick
        # by the driver (worse side only) while a StopTrade_ByDrawdown
        # latch holds
        self._block_work_by_stop_trade = False
        # Profit realized so far this run: closed cycles' fresh profit +
        # mid-cycle fuse closes + bite closes, at the moment each realizes
        # (the account balance the EA's percent thresholds divide by)
        self.realized_total = 0.0
        # Account funds supplier for the balance-scaled base lot (task #8):
        # run_interleaved wires a closure over both sides' realized totals
        # (+ current-tick floating for the equity variant); None = no
        # account context = currency_for_min_lot must stay 0.
        self._account_funds_fn = None
        # EA margin gate (free_check, logic_handler.mqh:1168): closure over
        # BOTH sides' state, wired by run_interleaved; fn(engine, price,
        # lot) -> the free margin left after opening. None (sequential
        # runs, fast engine) = gate off, bit-identical to before.
        self._free_margin_fn = None
        # Per-night swap conversion rate for a cross-currency portfolio leg
        # (task #60): Callable[[timestamp], float] wired by portfolio.py,
        # None everywhere else (swap stays on its single-rate snapshot -
        # see order_cost_usd's swap_rate_at param, costs.py).
        self._swap_rate_at = None
        # T-465 (2026-09-27): PER-DEAL conversion for the fast worker path.
        # None everywhere else (every existing path, the live layer included:
        # nothing outside supervisor_worker's --interleaved --conversion-mode
        # fast branch assigns it). There it is a costs.ContractRateFeed - THIS
        # side's USD contract at any instant, the rate the broker settles a deal
        # at. The engine keeps trading and booking in its static units (profit,
        # realized_total, guards, gates: the static trade path is what "fast"
        # keeps), and alongside, every realized chunk is ALSO valued deal by deal
        # (_deal_rate_value) and leaves on GridCycleResult.profit_deal.
        self._deal_rate_at = None
        # (costs_ver, day, value) memo for _accrued_open_costs
        self._accrued_costs_cache: tuple[int, int, float] | None = None
        # T-151: (costs_ver, day, trigger_price) memo for _money_close_trigger
        # - same key as _accrued_costs_cache (commissions move with the
        # basket, swap steps the threshold at the ROLLOVER_HOUR=0 boundary)
        self._money_close_cache: tuple[int, int, float] | None = None
        # (day, value) memo for _conv_day_factor
        self._conv_factor_cache: tuple[int, float] | None = None
        # минутные кэши время-части гейтов (см. _first_order_time_gates);
        # живут только при static settings (schedule is None)
        self._tg_first_cache: tuple[int | None, bool] = (None, False)
        self._tg_fo_stop_cache: tuple[int | None, bool] = (None, False)
        self._tg_add_cache: tuple[int | None, bool] = (None, False)
        # Daily TRADE-session-closed windows ([start_min, end_min) of server
        # time, task #107 2026-07-19): the tester REJECTS order sends with
        # [Market closed] inside them even while quote ticks flow (XAUUSD
        # 01:00-01:05, FX 00:00-00:05 - see symbol_spec.trade_closed_windows
        # for the real-log evidence). The EA retries every tick until the
        # session opens, so the net effect IS "deny the open/add on those
        # ticks". Denied LAST (after spread/vol) - the real rejection
        # happens at OrderSend, after every EA-side gate already ran and
        # armed its side effects. None/empty = old behavior (no gate).
        self._trade_closed_windows = [
            (int(a), int(b)) for a, b in (trade_closed_windows or [])
        ]
        # False = не материализовать пер-тиковую floating-кривую (батч
        # сверки сетов её не читает: profit/циклы/стоп-аут живые; экономит
        # ~15% занятой ветки и сотни МБ на 30М-тиковых окнах). Потребители
        # кривой (воркеры/метрики) живут на дефолте True.
        self._collect_float_curve = collect_float_curve
        # run_interleaved(stop_out_level_percent=...) ставит время
        # терминации теста стоп-аутом; None = счёт дожил до конца ленты
        self.stopped_out_at = None
        # Ядро-5 (телеметрия, PLAN_CORE §6, 2026-07-10): счётчики отказов
        # гейтов за прогон (ключ = гейт, значение = сколько ПОСЕЩЁННЫХ
        # оценок отказало; fast-движок посещает меньше тиков, чем slow -
        # величины сравнимы в рамках одного драйвера), реализованные
        # издержки раздельно, мин. уровень маржи (пишет интерливинг).
        # Чистая диагностика: торговые решения не трогает, гейт бит-в-бит.
        self.gate_denials: dict = {}
        # TLAP T08 (docs/TLAP_BACKLOG.md, 2026-07-17): counts how many
        # times _base_lot()'s balance-scaled first-order lot got floored
        # at market_lot_min instead of using the calculated size - the
        # real EA's own "minlot fallback on underfunded CurrencyFor001Lot"
        # behavior (already correctly ported, see _base_lot()'s docstring)
        # silently opens a smaller-than-planned first order instead of
        # refusing. Same Ядро-5 diagnostics-only shape as gate_denials:
        # pure counter, does not change which lot actually gets used.
        self.minlot_fallback_count = 0
        # T-180 п.2 (2026-09-07): how many order placements were REFUSED
        # because their volume normalized onto the 0.01 grid as 0.00 - a
        # volume a real MT5 broker rejects on volume_min. Unlike
        # minlot_fallback_count above this one is NOT diagnostics-only: the
        # refusal it counts changes the run (see _refuse_zero_volume). It
        # counts ATTEMPTS, not distinct orders - the EA retries the same
        # trigger on every tick while the entry conditions hold, exactly
        # like the margin gate's own spam, so on a degenerate config this
        # number is large by construction and its only honest reading is
        # "> 0 means the config carries a side that cannot trade".
        self.zero_volume_orders_refused = 0
        self.swap_paid = 0.0
        self.commission_paid = 0.0
        self.min_margin_level_percent = None
        # ОТЛОЖЕННЫЙ СТАРТ СЕТА (PLAN_CORE §2, 2026-07-10): до этого
        # момента сторона полностью МЕРТВА - семантика «EA приаттачен в
        # T»: тики до T не торгуются, не взводят гейт/ct-таймеры, не
        # пишут floating-кривую; строки расписания до T перепрыгиваются
        # курсором (применяется только строка приземления - как
        # bridge_replay при позднем старте). None = с первого тика,
        # бит-в-бит прежнее поведение. Разблокирует «подсадку» сетки
        # посреди прогона (каскадные схемы, run_portfolio с легом-сателлитом).
        # Fast-движки НЕ поддерживают (громкий отказ в их run()).
        self.start_time = None if start_time is None else pd.Timestamp(start_time).to_datetime64()
        # knee 1's actual lot = the whole cycle's compounding base
        # (get_base_lot returns the MIN order's lot for lvl != 1)
        self._cycle_base_lot: float | None = None
        # layer::correct_price rounds to the symbol's digits - recover them
        # from the point size (0.00001 -> 5).
        self._price_digits = max(0, int(round(-math.log10(self.point_size))))
        self.cycles: list[GridCycleResult] = []
        # (time, floating_pnl) at the end of every tick - floating_pnl is 0
        # whenever no cycle is open. Combine with ledger.py's active_balance
        # (which only moves at cycle close) to get a normalized equity curve -
        # see equity.py. CurveBuffer (parallel numpy arrays), NOT a list of
        # tuples - the tuple representation cost ~4.8GB per engine at 18.6M
        # ticks and killed real campaign workers with MemoryError (2026-07-07,
        # v4 first launch) - see engine/curves.py.
        self.floating_pnl_curve = CurveBuffer()

        # (time, margin_used_usd) recorded only when self.orders changes
        # (open/add/close) - a step function, not per-tick, since margin
        # uses each order's own open_price (tool_margin.mqh's calc_margin:
        # lot * contract_size * open_price / leverage - the position's OWN
        # open price, fixed at open time, NOT the current market price), so
        # it only moves when the open basket itself changes. Used by
        # engine/stop_out.py to detect a broker-style margin-call/stop-out
        # breach post-hoc across both directions' baskets combined - see
        # that module for why this can't be computed from self.cycles alone
        # after the fact (GridCycleResult only has aggregated levels/profit,
        # not each order's own open_price/lot).
        self.margin_curve = CurveBuffer()
        # Open lot volume, sampled at exactly the same instants as
        # margin_curve (see _record_margin). Both are needed to apply MT5's
        # hedged margin rule to the COMBINED account after the fact - core
        # #108, engine/hedged_margin.py.
        self.lot_curve = CurveBuffer()

        # NEVOD_GATE_STATS trip counters (diagnostic; see _GATE_STATS_PATH)
        self._gate_trips = {}
        self._gate_arm_times = []

        # take_profit_control_timing ("ct") mechanism - port of
        # logic_handler.mqh's is_ct_elapsed()/the "} else if (is_ct_elapsed)"
        # branch: every take_profit_control_timing seconds of no new level
        # being added, re-check whether the normal (tiered) TP would still
        # be a loss right now - if so, shrink the target to a tight
        # take_profit_control_noloss_fixpips breakeven-plus instead of
        # waiting for the full designed TP distance. Resets whenever a new
        # cycle opens or a level is added (mirrors _ct_timer.reset()).
        self._ct_last_reset_time = None
        # ns-твин _ct_last_reset_time: elapsed-проверка ct-таймера идёт на
        # КАЖДОМ no-action тике занятой стороны - np.timedelta64-арифметика
        # там съедала 40% прогона (py-spy 2026-07-10); целочисленное
        # сравнение бит-эквивалентно (граница решения ~90с << 2^53 нс).
        # Fast-движок продолжает читать datetime64-твин.
        self._ct_last_reset_ns = None
        self._ct_override_active = False
        # T-134: age-decay of the take. Self-healing flag - _update_decay ties
        # it to orders[0].open_time, so it needs no scattered reset (a fresh
        # basket has a young first knee and evaluates back to inactive).
        self._decay_active = False
        # T-613 stage A: the conditional tier gate's own flag, same lifecycle.
        self._age_tier_active = False
        # T-415: свопный член линии безубытка. Пересчитывается на границе
        # суток (своп начисляется в ролловер) и на смене корзины; при
        # ИЗМЕНЕНИИ бьёт _basket_ver, чем сам собой инвалидируется кэш
        # цены тейка и эпоха быстрых движков. Ноль при выключенном
        # рычаге - и тогда basket_tp_price его даже не складывает.
        self._tp_swap_term = 0.0
        self._tp_swap_cache = None

        # Cooldown-timer gates (is_spred_valid/is_vol_valid): once tripped,
        # block ALL opens (first order + adds) until the deadline, regardless
        # of whether the condition that tripped them still holds.
        # Armed by is_wait_stop_on_close() - blocks ONLY first-order opens
        # for pause_on_close_in_sec after the most recent close.
        self._last_close_time = None

        # First-order candle filter (logic_handler.mqh::can_open_first_order,
        # ported in engine/candle.py) - DISABLED by default (the master
        # switch candles_for_open_first_order defaults to 0, deliberately
        # unlike the native EA's shipped 3 - see EngineSettings). When a
        # caller enables it, first_order_bars must carry the filter's OWN
        # timeframe bars (OpenFirstOrderTF - M1 natively; columns
        # time/open/high/low/close, time = bar OPEN time, sorted ascending,
        # covering the tick range plus at least candles_for_open_first_order
        # bars of warmup before it). The filter's config fields aren't
        # supervisor-tunable (bridge_apply.mqh never touches them), so the
        # per-closed-bar decision is constant for the whole run per side ->
        # cached by closed-bar count in _candle_filter_allows(). Failing
        # loudly here (not silently running filterless) is the entire lesson
        # of the 2026-07-07 divergence investigation.
        if settings.candles_for_open_first_order != 0 and first_order_bars is None:
            raise ValueError(
                "candles_for_open_first_order is enabled but no first_order_bars were supplied - "
                "pass the filter timeframe's (natively M1 - OpenFirstOrderTF) OHLC bars, or set "
                "candles_for_open_first_order=0"
            )
        self.first_order_bars = first_order_bars
        self._fo_bar_close_times: np.ndarray | None = None
        self._fo_bar_open_times: np.ndarray | None = None
        self._fo_bar_duration: np.timedelta64 | None = None
        self._fo_filter_cache: dict[int, bool] = {}
        # is_strong_sleep()/skip_candles() (logic_handler.mqh ~1091-1110,
        # task #105 2026-07-19): on a candle-filter failure the real EA
        # doesn't just retry on the next bar close - it blocks EVERY
        # first-order check (the pattern re-evaluation never even runs)
        # until `skip_candles` more filter-TF bars have elapsed from the
        # CURRENTLY FORMING bar's own open time. None = not sleeping.
        self._strong_sleep_until: np.datetime64 | None = None
        self._last_deny: str | None = None  # NEVOD_ADDGATE_TRACE only
        if first_order_bars is not None and len(first_order_bars) > 0:
            bar_open_times = first_order_bars["time"].values
            if len(bar_open_times) > 1:
                bar_duration = bar_open_times[1] - bar_open_times[0]
            else:
                bar_duration = np.timedelta64(60, "s")  # single-bar edge case: assume the native M1
            self._fo_bar_open_times = bar_open_times
            self._fo_bar_duration = bar_duration
            self._fo_bar_close_times = bar_open_times + bar_duration

    def _current_margin_usd(self) -> float:
        return sum(o.lot * self.contract_size * o.open_price for o in self.orders) / self.account_leverage

    def _record_margin(self, time) -> None:
        self.margin_curve.append(time, self._current_margin_usd())
        # Lot total alongside it (core #108): margin_curve alone carries
        # sum(lot*open_price)*contract/leverage, from which the lot-weighted
        # price sum is recoverable, but NOT the lot volume - and MT5's hedged
        # rule needs both to know how much of the two sides overlaps. Without
        # this the post-hoc detector can only sum the sides, overstating used
        # margin up to 4x. Recorded here so every call site that already
        # samples margin samples lots at the identical instant.
        self.lot_curve.append(time, sum(o.lot for o in self.orders))

    def _record_floating_tick(self, i: int, time, value: float) -> None:
        """Per-tick floating-P&L recording hook for the shared tick step
        (_pending_mode_step). The fast engine overrides it to record into
        its piecewise-analytic representation (engine/floating_segments.py)
        instead of a dense per-tick buffer; here it IS the dense buffer -
        the reference engine keeps materializing one point per tick."""
        if self._collect_float_curve:
            self.floating_pnl_curve.append(time, value)

    def _normalize_lot(self, lot: float) -> float:
        """Port of the NormalizeDouble(lot, lot_exp) the EA applies to EVERY
        order volume right before sending it (open_lvl_handler's no_gap/
        inc_lot cases and generate_list_order_for_open alike) - a broker
        will not accept a 0.0129-lot order, so simulating with unrounded
        fractional lots silently diverges from anything the live bot could
        actually do. MQL's NormalizeDouble rounds half AWAY FROM ZERO
        (unlike Python's banker's round()), hence floor(+0.5) instead of
        round(). Found by the 2026-07-07 parity audit; note the EA computes
        each level's lot from the base lot's compounded factors and rounds
        ONCE at the end - it does NOT compound from the previous level's
        already-rounded lot - matched here exactly."""
        scale = 10 ** self.settings.lot_exp
        return np.floor(lot * scale + 0.5) / scale

    @staticmethod
    def _truncate_real_part(value: float, digits: int) -> float:
        """ext_string::truncate_real_part - TRUNCATION toward zero at
        `digits` decimals (NOT NormalizeDouble's half-away rounding); the
        epsilon guards float dust like 0.011*1000 = 10.999999... which a
        bare int() would truncate one whole step low."""
        scale = 10 ** digits
        return int(value * scale + 1e-9) / scale

    def _base_lot(self) -> float:
        """calc_lot::get_base_lot for a cycle's knee 1. Fixed lots unless
        currency_for_min_lot (CurrencyFor001Lot in newer bots) is set - then
        the v1.43 balance formula lot = truncate(lots * funds/threshold),
        floored at market_lot_min, where funds goes through the v1.54 MM
        block (balance-or-equity, minus NotUsedCurrency, x
        UsedCurrencyPercent/100 - all defaults reduce it to plain balance).
        The account funds come from run_interleaved's context; a
        sequential run has no cross-side balance and fails loudly rather
        than silently sizing off a wrong number."""
        s = self.settings
        if s.currency_for_min_lot <= 0:
            return self._normalize_lot(s.lots)
        if self._account_funds_fn is None:
            raise RuntimeError(
                "currency_for_min_lot (CurrencyFor001Lot) needs the interleaved account "
                "context - run this config through run_interleaved(), not a sequential "
                "single-side run"
            )
        funds = self._account_funds_fn(s.use_balance_for_mm)
        funds = (funds - s.not_used_currency) * s.used_currency_percent / 100.0
        scaled = self._truncate_real_part(s.lots * (funds / s.currency_for_min_lot), s.lot_exp)
        if scaled < s.market_lot_min:
            self.minlot_fallback_count += 1
        return self._normalize_lot(max(scaled, s.market_lot_min))

    def _dd_stress_corr_mult(self) -> float:
        """T-693 S3: the account-stress multiplier for the deep lot slope. Reads the
        JOINT drawdown (the guard measure, the same source the account guards read -
        written by the interleaved prelude on every visited tick; the per-side route
        never writes it and refuses the lever). 1.0 = off/neutral, bit for bit."""
        s = self.settings
        if (s.dd_lot_stress_percent > 0
                and self._account_dd_percent >= s.dd_lot_stress_percent):
            return s.dd_lot_stress_factor
        return 1.0

    def _dd_take_stress_mult(self) -> float:
        """T-693 S3 take-side: the account-stress multiplier for the falling take's corr
        terms - the same gate shape as the lot-side one, on the quantization-free knob."""
        s = self.settings
        if (s.dd_take_stress_percent > 0
                and self._account_dd_percent >= s.dd_take_stress_percent):
            return s.dd_take_stress_factor
        return 1.0

    def _lot_for_level(self, lvl: int, price: float | None = None,
                       gap_control: str | None = None) -> float:
        """calc_lot::get(). The cycle's base is knee 1's ACTUAL lot
        (get_base_lot returns the min order's lot for lvl != 1), so a
        balance-scaled knee 1 fixes the whole cycle's sizing; the max_lot
        cap is max_lot x that same base. price feeds the inc_lot chain
        (get_for_gap_control needs the candidate fill price). gap_control
        overrides the settings' control type - the margin gate's inc_lot
        refusal falls back to the plain no_gap lot for the same level
        (open_lvl_handler case inc_lot -> recurse no_gap)."""
        if lvl == 1:
            return self._base_lot()
        control = self.settings.gap_control if gap_control is None else gap_control
        base = self._cycle_base_lot if self._cycle_base_lot is not None else self._normalize_lot(self.settings.lots)
        if control == "inc_lot" and self.settings.mult_type == "last_order":
            lot = self._inc_lot_chain(base, price)
        elif control == "inc_lot":
            # get_by_min_order's inc_lot case is COMMENTED OUT in the EA
            # (calc_lot.mqh:133-135): the lot stays at the base, verbatim
            lot = base
        else:
            lot = base * tiers.lot_multiplier(self.settings, lvl,
                                              self._dd_stress_corr_mult())
        if self.settings.max_lot != 0.0:
            lot = min(lot, self.settings.max_lot * base)
        return self._normalize_lot(lot)

    def _inc_lot_chain(self, base: float, price: float | None) -> float:
        """get_by_last_order case inc_lot (calc_lot.mqh:158-179): re-chain
        get_for_gap_control over every consecutive pair of EXISTING order
        prices, then last order -> the candidate price."""
        result = base
        prices = [o.open_price for o in self.orders]
        if not prices:
            return result
        for i in range(1, len(prices)):
            result = self._gap_control_lot(i + 1, result, prices[i - 1], prices[i])
        if price is not None:
            result = self._gap_control_lot(len(prices) + 1, result, prices[-1], price)
        return result

    def _gap_control_lot(self, lvl: int, last_lot: float, last_price: float, price: float) -> float:
        """calc_lot::get_for_gap_control: the designed tier factor when the
        pair is an ordinary step, or a gap-boosted factor capped at
        gap_last_order_koef x the last lot when the pair cleared is_gap.

        NB the EA's own is_gap call here (calc_lot.mqh:81) dispatches into
        the 5-arg overload with the ORDER-TYPE ENUM implicitly converted to
        a double price - a suspicious-looking call this port does NOT
        replicate (we use the plain distance/step semantics the commented-
        out log line implies). Any bit-parity work on an inc_lot .set must
        first establish what the EA actually does at runtime there."""
        step = self._pips_to_price(tiers.grid_step_pips(self.settings, lvl))
        distance = (last_price - price) if self.is_buy else (price - last_price)
        factor = tiers.lot_factor(self.settings, lvl, self._dd_stress_corr_mult())
        if not self._is_gap(distance, step):
            return last_lot * factor
        gap_factor = factor * ((distance - step) / step) * self.settings.gap_lot_koef
        capped = last_lot * self.settings.gap_last_order_koef
        boosted = last_lot * (factor + gap_factor)
        return min(capped, boosted)

    def _pips_to_price(self, pips) -> float:
        """MQL-exact pip -> price-delta conversion: (pips * bit_multiplier)
        as an exact int, THEN * Point() - the same float chain as
        defines.mqh's pre-multiplied settings going through
        layer_market::to_points(). See __init__'s _bit_mult comment."""
        return (pips * self._bit_mult) * self.point_size

    # NB deliberately no _next_level_price() here: an anchor+step THRESHOLD
    # rounds differently than the EA's get_distance() SUBTRACTION on
    # exact-touch ticks - every add-trigger must compare distance >= step
    # (see the fast engine's level mask and dda15b8f lvl-11, 2026-07-08).

    def _add_step(self, step: float) -> float:
        """The ADD-gate compare step, optionally epsilon-adjusted (core #108
        UPDATE 41, NEVOD_TOUCH_EPS=1): treat an EXACT decimal touch as a
        fill by comparing against step - point/2.

        Why: the real tester's tick doubles are NOT clean decimal parses -
        the 17-digit touch_probe (GBPCAD, 2026-07-24) showed them built by
        the tick generator with per-value ulp noise biased UPWARD (88 above
        the parse / 15 below / 300 equal of 403 values), while our cache
        holds copy_ticks parses. At an exact touch the compare is decided
        by that unreproducible noise: the tester filled 2 of the 3 observed
        touches, our parse arithmetic skipped all 3 - and one skipped touch
        (GBPCAD_s0's level 8, landing on the absolute peak of the move)
        silently decided a whole year (+117%). Half a point cannot change
        any non-touch decision (real prices are point-quantized), so the
        epsilon only flips the tie-break, from always-skip to always-fill -
        matching the tester's observed majority. Env-gated for the fleet
        A/B; the boundary itself is irreducibly stochastic in the tester.

        Made PER-SET 2026-07-25: the primary switch is now the config field
        settings.touch_epsilon (scoped to one set, stamped in the config, so
        it cannot leak across a sweep). The module-global NEVOD_TOUCH_EPS env
        stays as a fleet-wide A/B override on top. Enable per set ONLY after
        tracing that set's divergence to an exact touch the real tester
        filled - never as a blanket default (see settings.py's field note)."""
        use_eps = getattr(self.settings, "touch_epsilon", False) or _TOUCH_EPS
        return step - self.point_size * 0.5 if use_eps else step

    def _basket_entries(self) -> list[BasketEntry]:
        """The combined depth-sorted basket calc_take_profit::get() iterates
        over. Market orders alone are already depth-ordered by construction
        (levels only ever deepen), so the sort only runs when pendings have
        to be interleaved - keeps the no-pending float summation order
        exactly what it was before pendings existed."""
        if self.commission_settings is not None:
            # the ENTRY deal's commission, visible on the open position and
            # added into the no-loss line by tool_take_profit.mqh:59 - the
            # demo tester genuinely charges it (see basket_tp_price's
            # docstring; solved from real TP values 2026-07-08)
            # ЦЕНТОВОЕ ОКРУГЛЕНИЕ ДОХОДИТ И СЮДА (T-091, 17.08.2026). Раньше
            # commission_usd() звался НАПРЯМУЮ, минуя order_cost_usd(), где
            # живёт round_to_cents - поэтому флаг round_costs_to_cents влиял
            # на книгу учёта и НЕ влиял на уровень тейка. Доказано прогоном
            # всего штормового окна с флагом: деньги сдвинулись
            # (liq -58 245.77 -> -58 236.50), а след корзин вышел байт в байт
            # тем же. Тестер книжит комиссию сделки в ЦЕЛЫХ ЦЕНТАХ, и на
            # золоте 0.02 лота это 0.0873 -> 0.09, что ставит уровень
            # безубытка ровно на половину пункта.
            _round_cents = self.settings.round_costs_to_cents

            def _entry_commission(o) -> float:
                c = commission_usd(o.lot, o.open_price, self._entry_contract_size(o),
                                   self.commission_settings)
                return round(c, 2) if _round_cents else c

            entries = [
                BasketEntry(o.open_price, o.lot, False, _entry_commission(o))
                for o in self.orders
            ]
        else:
            entries = [BasketEntry(o.open_price, o.lot, False) for o in self.orders]
        if self.pending_stops:
            entries += [BasketEntry(p.price, p.lot, True) for p in self.pending_stops]
            entries.sort(key=(lambda e: -e.open_price) if self.is_buy else (lambda e: e.open_price))
        return entries

    def _tiered_pips(self, order_count: int) -> int:
        """T-613 stage A gate: the falling tier chain applies only while the
        basket's calendar age exceeds take_proffit_level_age_hours (and the
        age_tier arm is armed); a younger basket - or hours <= 0, the lever
        off - takes the plain chain, bit for bit."""
        if self.settings.take_proffit_level_age_hours > 0.0:
            if not self._age_tier_active or not self.settings.take_proffit_level_age_tier:
                return self.settings.take_proffit
        return tiers.tp_pips(self.settings, order_count, self._dd_take_stress_mult())

    def _static_tp_price(self, reference_price: float) -> float:
        """The tier-driven TP (calc_take_profit::get() using orders_count's
        own tp_type/tp_pips tiering) - ignores the ct-timer override. NB the
        tier count is orders_count.all(): pendings INCLUDED, per the EA's
        positional lvl renumbering."""
        order_count = len(self.orders) + len(self.pending_stops)
        tp_type = tiers.tp_type_for(self.settings, order_count)
        pips = self._tiered_pips(order_count)
        # layer::correct_price at calc_take_profit::get's return: the EA's
        # TP is a 5-digit price, not a raw float - an unrounded target can
        # trigger one tick earlier/later than the real pass (the +-$0.01-
        # 0.02 per-cycle medians of the 2026-07-08 diffs).
        # Offset passed as int POINTS * Point() - the EA's own float chain
        # (see _pips_to_price) - not pips * pip_size.
        # Cached on the basket version: the value is price-independent
        # (without_loss collapses to wavg + costs/lots; verified bit-exact
        # by the determinism gate), so reference_price only matters on the
        # recompute after a mutation.
        if self._stp_ver == self._basket_ver:
            return self._stp_val
        self._stp_val = self._correct_price(basket_tp_price(
            self._basket_entries(), tp_type, pips * self._bit_mult,
            self.point_size, self.contract_size, reference_price, self.is_buy,
            self._tp_swap_term,
        ))
        self._stp_ver = self._basket_ver
        return self._stp_val

    def _decay_deadline(self):
        """T-134: the datetime64 instant at which the basket's take starts
        decaying, or None if the lever is off or the basket is empty. A whole
        SECONDS offset from the first knee's open_time - kept as datetime64 (not
        an int64 in some hand-picked unit) so numpy owns the unit promotion and
        the fast engine's searchsorted lands on the SAME tick the slow loop
        flips the flag. An int-ns computed by hand mismatched _time_ns's own
        unit (seconds) and the flag never armed - caught by
        test_t134_take_decay before any run."""
        n = self.settings.take_profit_decay_after_hours
        if n <= 0.0 or not self.orders:
            return None
        return self.orders[0].open_time + np.timedelta64(int(round(n * 3600.0)), "s")

    def _noloss_swap_on(self) -> bool:
        """Взведён ли рычаг T-415 на этой стороне."""
        return getattr(self.settings, "noloss_swap_mode", "off") != "off"

    def _accrued_open_swap(self, time) -> float:
        """ТОЛЬКО своп ещё открытых ордеров, в валюте счёта (минус = расход).

        Близнец _accrued_open_costs без комиссионной половины, и это не
        придирка: комиссия уже сидит в линии безубытка через BasketEntry.cost,
        поэтому взять готовый агрегат целиком значило бы посчитать её дважды.
        Кэш тот же по смыслу - (версия издержек, календарный день): своп
        меняется только на ролловере в 0 часов.
        """
        if not self.orders or self.swap_settings is None:
            return 0.0
        day_key = int(time.astype("datetime64[D]").astype("int64"))
        cache = self._tp_swap_cache
        if cache is not None and cache[0] == self._costs_ver and cache[1] == day_key:
            return cache[2]
        rnd = self.settings.round_costs_to_cents
        total = 0.0
        for o in self.orders:
            s = self._swap_cost(o.open_time, time, o.lot)
            total += round(s, 2) if rnd else s
        self._tp_swap_cache = (self._costs_ver, day_key, total)
        return total

    def _update_tp_swap(self, time) -> None:
        """Пересчитать свопный член линии безубытка (T-415).

        Бьёт _basket_ver ТОЛЬКО при изменении значения - ровно как
        _update_decay и ct-таймер. Без этого кэш цены тейка (_tp_ver/_stp_ver)
        и эпоха быстрых движков не узнали бы, что линия уехала, и slow
        разошёлся бы с fast молча.

        РЕЖИМ cost_only - осознанный выбор, а не осторожность: у стороны с
        положительным свопом член двигает цель НАВСТРЕЧУ рынку и учащает
        брокерский отказ "Invalid stops", которого движок не моделирует.
        Производить несмоделированный отказ рычагом запрещено правилом про
        непроверенные допущения, поэтому в cost_only берётся только расход.
        """
        mode = getattr(self.settings, "noloss_swap_mode", "off")
        if mode == "off":
            term = 0.0
        else:
            term = self._accrued_open_swap(time)
            if mode == "cost_only" and term > 0.0:
                term = 0.0
        if term != self._tp_swap_term:
            self._tp_swap_term = term
            self._basket_ver += 1

    def _update_decay(self, time) -> None:
        """Flip the age-decay flag and invalidate the TP cache on the
        transition only, exactly as the ct-timer bumps _basket_ver (line
        ~1013). Called before _tp_and_hit in both step loops."""
        deadline = self._decay_deadline()
        active = bool(deadline is not None and time >= deadline)
        if active != self._decay_active:
            self._decay_active = active
            self._basket_ver += 1

    def _age_tier_deadline(self):
        """T-613 stage A: the instant at which the conditional falling tier
        arms - the basket's calendar age (first knee's open_time) exceeds
        take_proffit_level_age_hours. The SAME clock and deadline shape as
        _close_by_age_deadline / _decay_deadline, deliberately."""
        n = self.settings.take_proffit_level_age_hours
        if n <= 0.0 or not self.orders:
            return None
        return self.orders[0].open_time + np.timedelta64(int(round(n * 3600.0)), "s")

    def _update_age_tier(self, time) -> None:
        """Flip the age-tier flag and invalidate the TP caches on the
        transition only (the _tiered_pips gate reads it)."""
        deadline = self._age_tier_deadline()
        active = bool(deadline is not None and time >= deadline)
        if active != self._age_tier_active:
            self._age_tier_active = active
            self._basket_ver += 1

    def _scaled_tp_price(self, reference_price: float) -> float:
        """The tier take with every ACTIVE scaling applied, floored at
        breakeven (0 pips). Mirrors _static_tp_price's integer-points chain.

        Two scalings multiply here, and neither is a reason to ignore the
        other - they answer the same question (this basket no longer
        justifies its tier target) for different reasons: T-134 age decay,
        and the T-351 post-exit factor. With the partial exit off the second
        factor is absent and the expression is byte-for-byte the old
        decay-only one.
        """
        scale = 1.0
        if self._decay_active:
            scale *= (1.0 - self.settings.take_profit_decay_frac)
        if self._partial_exit_count:
            # the exit moved the weighted average: holding the pre-exit tier
            # target asks the survivors for a level they no longer justify
            scale *= self.settings.partial_exit_take_factor
        order_count = len(self.orders) + len(self.pending_stops)
        tp_type = tiers.tp_type_for(self.settings, order_count)
        base_pips = self._tiered_pips(order_count)
        dec_pips = max(0, int(round(base_pips * scale)))
        return self._correct_price(basket_tp_price(
            self._basket_entries(), tp_type, dec_pips * self._bit_mult,
            self.point_size, self.contract_size, reference_price, self.is_buy,
            self._tp_swap_term,
        ))

    def _tp_price(self, reference_price: float) -> float:
        if self._tp_ver == self._basket_ver:
            return self._tp_val
        if self._ct_override_active:
            self._tp_val = self._correct_price(basket_tp_price(
                self._basket_entries(), "tp_level_without_loss",
                self.settings.take_profit_control_noloss_fixpips * self._bit_mult,
                self.point_size, self.contract_size, reference_price, self.is_buy,
                self._tp_swap_term,
            ))
        elif self._decay_active or self._partial_exit_count:
            # T-134: ct-override (already breakeven) takes precedence; decay
            # only touches the ordinary tier target. T-351 joins it on the
            # same branch - both are multiplicative scalings of the tier
            # take, and _scaled_tp_price applies whichever are active.
            self._tp_val = self._scaled_tp_price(reference_price)
        else:
            self._tp_val = self._static_tp_price(reference_price)
        self._tp_ver = self._basket_ver
        return self._tp_val

    def _settle_after_mutation(self, close_side_price: float) -> None:
        """Call immediately after a mutation that recomputes the basket TP
        (currently: _add_level, via the two _resolve_add_trigger call
        sites), AT THAT SAME TICK's close-side price - mirrors the real
        EA's set_tp() -> OrderModify attempt, which happens synchronously
        with the mutation, same tick, same price.

        If the freshly (re)computed TP is ALREADY on the "hit" side of
        THIS price, the broker would reject attaching it: confirmed live
        (task #105, 2026-07-18) - GBPJPY 2025-01-07 02:52:35, an add
        (orders #149/#152) recomputed the basket TP to 197.915, ABOVE the
        current ask (197.883) for a SELL, and the OrderModify was
        rejected 3x with "Invalid stops" (a TP already past the market is
        not a valid order). Arms _tp_invalid_stage=2 so _tp_and_hit()
        reports no hit for the NEXT TWO calls before finally firing -
        matching the EA's manual is_need_close_orders() fallback, which
        costs two extra ticks versus a broker TP that attaches cleanly:
          tick M   (here): the mutation + the (rejected) modify attempt.
          tick M+1: is_need_close_orders() (logic_handler.mqh:759, top of
                    tick_handler()) finds price already past _last_tp -
                    logs it, ARMS a zero-second close timer, and RETURNS
                    without closing.
          tick M+2: the timer reads elapsed -> close_all_lvls() actually
                    executes the market close - and, because that branch
                    returns right after (logic_handler.mqh:100-116), the
                    reopen does NOT happen on this same tick either (the
                    normal same-tick reopen in _reopen_after_tp_close
                    only models the OTHER path - a broker TP that
                    attached cleanly and auto-fired before OnTick, which
                    genuinely does let tick_handler() reopen knee 1
                    immediately, per ENGINE_PARITY.md's row 78).
          tick M+3: ordinary "no orders -> try to open first order" flow
                    reopens knee 1 one tick later than a clean-attach
                    close would, hence one tick's worth of price movement
                    lower for this SELL (bid=197.863, not the M+2 tick's
                    197.866) - the exact 0.6-pip seed of the GBPJPY SELL
                    add-level miss this fixes.

        The overwhelming majority of adds do NOT hit this - a normal TP
        sits away from the market by construction, so this is a no-op on
        every one of those (confirmed: the reference test suite's other
        same-tick-add-then-next-tick-close cases are untouched - only a
        TP that lands on the wrong side of price at the INSTANT it's
        computed triggers the fallback)."""
        tp = self._tp_price(close_side_price)
        hit = (close_side_price >= tp) if self.is_buy else (close_side_price <= tp)
        if hit:
            self._tp_invalid_stage = 2

    def _tp_and_hit(self, close_side_price: float) -> tuple[float, bool]:
        """tp = self._tp_price(...); hit_tp = the usual >=/<= compare -
        PLUS the two extra ticks of the "Invalid stops" fallback armed by
        _settle_after_mutation() (see its docstring for the full story)."""
        tp = self._tp_price(close_side_price)
        hit = (close_side_price >= tp) if self.is_buy else (close_side_price <= tp)
        if self._tp_invalid_stage == 2:
            # tick M+1: is_need_close_orders() only just detects it - arms
            # the EA's own close timer, does not close yet.
            self._tp_invalid_stage = 1
            return tp, False
        if self._tp_invalid_stage == 1:
            # tick M+2: the timer reads elapsed - close_all_lvls() ALWAYS
            # fires here regardless of price (the EA doesn't re-check the
            # condition, only the timer).
            self._tp_invalid_stage = 0
            self._suppress_reopen_once = True
            return tp, True
        return tp, hit

    def _profit_at_price(self, price: float) -> float:
        return sum(
            ((price - o.open_price) if self.is_buy else (o.open_price - price)) * self.contract_size * o.lot
            for o in self.orders
        )

    @staticmethod
    def _time_ns(time) -> int:
        try:
            return int(time.astype("int64"))       # np.datetime64 - горячий путь
        except AttributeError:
            return int(pd.Timestamp(time).value)   # pd.Timestamp в тестах/скриптах

    @classmethod
    def _ea_deadline(cls, time, interval_sec: int) -> np.datetime64:
        """timer_t::create(interval)'s expiry instant, in EA time semantics.

        MQL datetimes are WHOLE SECONDS (TimeCurrent() truncates the tick's
        milliseconds), so a timer armed on a tick at 15:15:38.743 starts at
        15:15:38 and elapses on the first tick whose truncated second
        reaches 15:17:38 - i.e. a tick at 15:17:38.050 already re-checks.
        Arming from the raw millisecond timestamp instead (the pre-2026-07-19
        behavior) made every cooldown expire up to 999ms LATER than the EA's,
        and because re-arms happen at the re-check moment, the sub-second
        error compounds across a pause chain - enough to flip WHICH tick a
        120s vol-pause expiry lands on relative to an M1 bar boundary, which
        is exactly what decides a first-order open under a tight
        VolCandleMaxSize (task #105, SELL 01-08's real 15:18:00 open).
        Deadlines returned here are second-aligned, so the existing strict
        `time < deadline` blocked-checks match timer_t::is_elapsed()'s
        `(int)(now - start) >= interval` in both directions."""
        t_ns = cls._time_ns(time)
        start_sec_ns = t_ns - (t_ns % 1_000_000_000)
        return np.datetime64(start_sec_ns + interval_sec * 1_000_000_000, "ns")

    def _set_ct_reset(self, time) -> None:
        """Единая точка сброса ct-таймера: держит datetime64-твин (его
        читает fast-движок) и ns-твин (его сравнивает горячий путь)."""
        self._ct_last_reset_time = time
        self._ct_last_reset_ns = self._time_ns(time)

    def _maybe_apply_ct_timer(self, time, time_ns: int | None = None) -> bool:
        """Port of the "} else if (is_ct_elapsed(...))" branch: only
        evaluated on ticks where neither a first-order-open nor a level-add
        happened, mirroring is_can_open_order()'s all-or-nothing gating in
        the real EA.

        RETURNS whether the ct branch actually FIRED, i.e. the truth value of
        the EA's is_ct_elapsed(). The caller needs it because the EA has a
        THIRD branch after this one - the final `else`, reached when neither
        an add nor the ct timer happened - and that branch carries the second
        pending-stop alignment (T-085). Before 2026-08-18 nothing downstream
        asked, so this returned None.

        time_ns: the tick's epoch-ns as a plain integer, when the caller
        already has it (_step_tick passes _rt_times_ns[i] - an int64 VIEW
        of the tick times, zero copy). Skips the per-call datetime64
        boxing/astype that py-spy showed at ~15%% of a dense-set pass
        (бенчмарк XAUUSD 2026-07-10). Identical value by construction:
        datetime64[ns] IS its int64 ns count."""
        timing = self.settings.take_profit_control_timing
        if timing == 0 or not self.orders:
            return False

        if self._ct_first_tick_pending:
            # is_ct_elapsed()'s _is_first_tick: the very first evaluation of
            # the BOT'S LIFE (once per run, not per cycle - reset_vars()
            # never touches the flag) fires the ct check IMMEDIATELY,
            # without waiting out the timer (logic_handler.mqh:894-897).
            # Confirmed live on 3c0fb03d's first cycle (2025-01-02 10:00):
            # the real pass switched to the no-loss TP right away and exited
            # with 2 levels/+2.80 while python waited the full 90s baseline
            # and deepened to 10 levels/+69.48 (2026-07-08).
            self._ct_first_tick_pending = False
        elif self._ct_last_reset_ns is None:
            self._set_ct_reset(time)
            return False
        else:
            now_ns = time_ns if time_ns is not None else self._time_ns(time)
            # timer_t compares WHOLE-SECOND datetimes ((int)(TimeCurrent() -
            # start) >= interval) - millisecond-precision arithmetic here made
            # every ct deadline fire up to 999ms later than the EA's, drifting
            # the 90s chain a tick at a time (task #105, 2026-07-19)
            if (now_ns // 1_000_000_000) - (self._ct_last_reset_ns // 1_000_000_000) < timing:
                return False

        self._set_ct_reset(time)

        order_count = len(self.orders)
        if tiers.tp_type_for(self.settings, order_count) == "tp_level_without_loss":
            # already past take_proffit_level3 - already a no-loss target, ct
            # override is moot. The BRANCH still fired: the EA's is_ct_elapsed
            # was true and its else-if body ran, which is what the return
            # value reports.
            return True

        normal_tp = self._static_tp_price(self.orders[-1].open_price)
        profit_on_tp = self._profit_at_price(normal_tp)
        # the EA's ct branch counts pending rungs BEFORE the TP line too -
        # they will have filled (and be losing from their own price) by the
        # time price walks to the TP (logic_handler.mqh:209-211)
        for p in self.pending_stops:
            before = (p.price < normal_tp) if self.is_buy else (normal_tp < p.price)
            if before:
                distance = (normal_tp - p.price) if self.is_buy else (p.price - normal_tp)
                profit_on_tp += distance * self.contract_size * p.lot
        new_override = bool(profit_on_tp < 0.0)
        if new_override != self._ct_override_active:
            self._basket_ver += 1
            self._costs_ver += 1
        self._ct_override_active = new_override
        return True

    def _is_spread_valid(self, time, spread_points: float) -> bool:
        """Port of is_spred_valid(): a cooldown-timer gate on top of the raw
        threshold check - once tripped, stays blocked for
        max_spread_stop_trading_timing seconds regardless of the spread
        narrowing again in the meantime.

        SHARED-GLOBALS STATUS (2026-07-08 dda15b8f lvl-15, 2026-07-09
        a49bc09e knee-7): in the EA this timer and the vol timer are
        file-scope GLOBALS shared by the long and short handlers - a flat
        opposite side arms and expires them through events this side never
        looks at. In SEQUENTIAL per-side runs (the historical mode, still
        the campaign default) each engine only models its OWN evaluations:
        an every-tick shared model was tried 2026-07-08 and REGRESSED (it
        over-arms: the EA stops evaluating entirely when both sides are
        gridded with no candidates, letting the timer quietly expire), so
        per-side remains sequential mode's closest tractable model. The
        EA-faithful model is run_interleaved(): both sides step the same
        tick in EA order (short first) with ONE GateTimers instance, so
        arming/expiry happen exactly at each side's real evaluation
        moments."""
        max_spread = self.settings.max_spread
        if _GATE_STATS_PATH:
            self._gate_trips["spread_calls"] = self._gate_trips.get("spread_calls", 0) + 1
            self._gate_trips["spread_max_seen"] = max(
                self._gate_trips.get("spread_max_seen", 0), int(spread_points))
        if max_spread == 0:
            return True

        if self._gates.spread_until is not None and time < self._gates.spread_until:
            return False

        # The EA PRE-MULTIPLIES the MaxSpread input by bit_multiplier like
        # every other pip-denominated input (defines.mqh:844: max_spread =
        # MaxSpread * bit_multiplier), so its is_spred_valid() compares raw
        # broker points against input*10. Found 2026-07-09 via the a49bc09e
        # knee-7 divergence: this port compared against the raw input,
        # making the gate 10x stricter than the EA's.
        if spread_points > max_spread * self._bit_mult:
            if _GATE_STATS_PATH:
                self._gate_trips["spread"] = self._gate_trips.get("spread", 0) + 1
                self._gate_arm_times.append((time, int(spread_points)))
            timing = self.settings.max_spread_stop_trading_timing
            if timing != 0:
                # timer_t truncates the arming tick to whole seconds - see
                # _ea_deadline's docstring (task #105, 2026-07-19)
                self._gates.spread_until = self._ea_deadline(time, int(timing))
                if _COOLDOWN_TRACE_PATH:
                    # the EA logs the arm only when timing != 0 (logic_handler
                    # .mqh:1030-ish), so trace inside this branch to keep the
                    # two streams 1:1
                    _cooldown_trace("SPR", self.is_buy, time, int(spread_points),
                                    max_spread * self._bit_mult, int(timing),
                                    self._gates.spread_until)
            return False

        return True

    def _is_vol_valid(self, time, bar_range_pips: float) -> bool:
        """Port of is_vol_valid(): same cooldown-timer shape as spread, keyed
        off the current in-progress bar's high-low range instead. Same
        shared-globals caveat as _is_spread_valid."""
        max_size = self.settings.vol_candle_max_size
        if max_size == 0:
            return True

        if self._gates.vol_until is not None and time < self._gates.vol_until:
            return False

        if bar_range_pips > max_size:
            if _GATE_STATS_PATH:
                self._gate_trips["vol"] = self._gate_trips.get("vol", 0) + 1
            timing = self.settings.vol_stop_trade_timing
            if timing != 0:
                # timer_t truncates the arming tick to whole seconds - see
                # _ea_deadline's docstring (task #105, 2026-07-19)
                self._gates.vol_until = self._ea_deadline(time, int(timing))
                if _COOLDOWN_TRACE_PATH:
                    # is_vol_valid (logic_handler.mqh:1059-1061) logs inside
                    # the same timing != 0 branch, and prints POINTS on both
                    # sides of the comparison
                    _cooldown_trace("VOL", self.is_buy, time,
                                    round(bar_range_pips * self._bit_mult),
                                    max_size * self._bit_mult, int(timing),
                                    self._gates.vol_until)
            return False

        return True

    def _candle_filter_allows(self, time) -> bool:
        """Port of the can_open_first_order() candle-pattern part of
        logic_handler.mqh's first-order gate (the rest of that gate lives in
        _can_open_first_order below). True when the filter is disabled.

        is_strong_sleep()/skip_candles() (task #105, 2026-07-19): a FAILED
        check doesn't just get re-tried on the next closed bar - the real
        EA sleeps (skips re-evaluating the pattern at all) for a number of
        filter-TF bars that depends on WHICH check failed (see candle.
        can_open_first_order's return contract). Checked BEFORE the
        per-closed-bar-count cache, matching MQL's own !is_strong_sleep()
        && ... && can_open_first_order() short-circuit order - while
        asleep, can_open_first_order() is never even called, so a pattern
        that would transiently pass during the sleep window is never seen
        (this project's OLD assumption that per-bar polling is
        "behaviorally equivalent" to the sleep was never verified and is
        wrong - see candle.py's module docstring)."""
        n = self.settings.candles_for_open_first_order
        if n == 0:
            return True

        if self._strong_sleep_until is not None:
            if time < self._strong_sleep_until:
                return False
            self._strong_sleep_until = None  # elapsed - GC_DISPOSE_IF equivalent

        closed_count = int(self._fo_bar_close_times.searchsorted(np.datetime64(time, "ns"), side="right"))
        cached = self._fo_filter_cache.get(closed_count)
        if cached is not None:
            return cached

        det = {} if _CANDLE_TRACE_PATH else None
        # 27.11 fix (the fv hang, core-digger's verdict): the filter reads only the last n+1
        # bars (candle.py: len + iloc[-shift], shift<=n) - the PREFIX copy iloc[:closed_count]
        # was O(estimations x window) (46 993 evals x ~36.5e9 rows on the incident's cell) and
        # the vol gate multiplies the evaluation frequency. The constant-size TAIL is bit-exact
        # (the probe on the incident's own tape: 4985 = 4985 cycles).
        allowed, skip = candle.can_open_first_order(
            self.first_order_bars.iloc[max(0, closed_count - n - 1):closed_count],
            self.is_buy, self.settings, self.pip_size,
            point_size=self.point_size, detail=det,
        )
        self._fo_filter_cache[closed_count] = allowed
        if not allowed and skip > 0 and self._fo_bar_open_times is not None and closed_count < len(self._fo_bar_open_times):
            # skip_candles(skip): sleep until `skip` more filter-TF bars
            # have elapsed from the CURRENTLY FORMING bar's own open time
            # (not from `time` itself) - matches timer_t::create(
            # need_candle_time_open - time_current()) exactly.
            current_bar_open = self._fo_bar_open_times[closed_count]
            self._strong_sleep_until = current_bar_open + skip * self._fo_bar_duration
        if _CANDLE_TRACE_PATH:
            with open(_CANDLE_TRACE_PATH, "a", encoding="utf-8") as _cfh:
                _cfh.write(
                    f"{time} {'BUY ' if self.is_buy else 'SELL'} bars={closed_count} "
                    f"allowed={int(allowed)} reason={det.get('reason')} "
                    f"size={det.get('size')} skip={skip} "
                    f"sleep_until={self._strong_sleep_until}\n")
        return allowed

    def _can_open_first_order(self, time, spread_points: float, bar_range_pips: float,
                              open_side_price: float | None = None) -> bool:
        # open_positions/open_first_order: the supervisor's own master
        # switches (bridge_apply.mqh) - open_positions gates first-order AND
        # adds alike (see EngineSettings' docstring), open_first_order only
        # new cycles. A static EngineSettings with no schedule attached
        # defaults both True, so this is a no-op unless engine/schedule.py
        # is driving them.
        if not self.settings.open_positions or not self.settings.open_first_order:
            self._deny("fo_supervisor_switch")
            return False
        # Account-level blocks (task #7; all no-ops outside run_interleaved):
        # _is_block_work / _block_work_by_stop_trade gate first orders AND
        # adds (is_can_open_order's leading checks).
        if self._is_block_work or self._block_work_by_stop_trade:
            self._deny("fo_block_work")
            return False
        # EXACT MQL evaluation order from here on (task #105, 2026-07-19).
        # It matters for the stateful gates: the candle filter arms
        # skip_candles() strong sleeps whenever it is REACHED and fails, and
        # the spread/vol cooldown timers re-arm whenever THEY are reached and
        # fail - so a check evaluated on the wrong side of the filter (the
        # old order had the No1Order drawdown block and is_stop_trade_time
        # BEFORE it) suppresses/creates side effects at moments the real EA
        # doesn't, and the divergent timer phase then decides which tick a
        # first order actually opens on.
        # is_can_open_first_order: ... !is_strong_sleep() && trade times &&
        # can_open_first_order() [filter] && !is_wait_stop_on_close() &&
        # !is_drawdown_percent_block() && ... && is_leverage_valid() &&
        # final_stop_trading > now; THEN the outer is_can_open_order tail:
        # !is_stop_trade_time() && is_spred_valid() && is_vol_valid().
        if not self._first_order_time_gates(time):
            self._deny("fo_time_or_filter")
            return False
        if not gating.is_close_pause_elapsed(self.settings, self._last_close_time, time):
            self._deny("fo_pause_on_close")
            return False
        if (self._no1order_by_drawdown_percent > 0
                and self._account_dd_percent > self._no1order_by_drawdown_percent):
            self._deny("fo_no1order_dd")
            return False
        if not gating.is_leverage_valid(self.settings, self.account_leverage):
            self._deny("fo_leverage")
            return False
        if not gating.is_within_final_grid_date(self.settings, time):
            self._deny("fo_final_grid")
            return False
        if self._first_order_stop_trade_blocked(time):
            self._deny("fo_stop_trade_time")
            return False
        if not self._is_spread_valid(time, spread_points):
            self._deny("fo_spread")
            return False
        if not self._is_vol_valid(time, bar_range_pips):
            self._deny("fo_vol")
            return False
        if self._trade_session_closed(time):
            self._deny("fo_market_closed")
            return False
        # Т80 re-entry gate. LAST on purpose, for the same reason
        # _trade_session_closed is last: it is not an EA gate, and every
        # stateful EA gate above must still arm its sleeps and cooldown
        # timers exactly as it would without this feature. Checked here, only
        # the final verdict changes. Inert unless a depth close armed it.
        if self._depth_gate_time is not None and open_side_price is not None \
                and self._depth_gate_blocks(time, open_side_price):
            self._deny("fo_depth_gate")
            return False
        return True

    def _trade_session_closed(self, time) -> bool:
        """True while the SYMBOL's trade session is closed (the tester
        rejects order sends with [Market closed]) - see __init__'s
        _trade_closed_windows comment. Not an EA gate: modeled as the
        broker-side rejection it is, checked after every EA gate."""
        if not self._trade_closed_windows:
            return False
        minute = (self._time_ns(time) // 60_000_000_000) % 1440
        for start, end in self._trade_closed_windows:
            if start <= minute < end:
                return True
        return False

    def _deny(self, key: str) -> None:
        d = self.gate_denials
        d[key] = d.get(key, 0) + 1
        if _ADDGATE_TRACE_PATH:
            # remembered so the add-gate trace can name the sub-gate that
            # refused without re-running it (re-running would ARM the
            # cooldown timers a second time and corrupt the run)
            self._last_deny = key

    def _refuse_zero_volume(self, lot: float, key: str) -> bool:
        """True when `lot` is a volume no broker would accept - and then the
        caller must NOT place the order (T-180 п.2, 2026-09-07).

        THE HOLE THIS CLOSES. max_lot is a COEFFICIENT of the base lot
        (_lot_for_level: `min(lot, self.settings.max_lot * base)`), and the
        product is rounded onto the 0.01 volume grid by _normalize_lot. A cap
        BELOW ONE therefore falls inside the rounding quantum: max_lot 0.28 at
        a 0.01 base gives 0.0028 -> 0.00, and fourteen knees of fifteen used to
        be appended with ZERO volume. A real MT5 rejects such an order on
        volume_min; this engine accepted it into the basket, where the phantom
        held a slot of max_open_orders and advanced the level counter the grid
        step is computed from - it WIDENED THE GRID WITHOUT CARRYING RISK and
        the config's floor came out understated. Measured: 7 757 of 164 205
        catalog cards (4.7%) carry such a side, and in four catalogs the BEST
        card was one of them.

        WHY EXACTLY `lot <= 0.0` AND NOT `lot < market_lot_min`. Only the zero
        is certain. Everything the engine sends has already been through
        _normalize_lot, so on the standard lot_exp=2 grid the smallest non-zero
        volume it can produce IS 0.01 - which is volume_min on every account
        this project has ever run - and the two conditions coincide there. On
        an account whose volume_min is larger, refusing at market_lot_min would
        be a behavior change nothing has verified against a real MT5 log, and
        this project does not model broker rejections it has not seen (see
        CLAUDE.md's "no unverified broker never rejects this" rule). So: the
        zero is refused because it is impossible everywhere; the rest of the
        volume_min question stays UNVERIFIED in ENGINE_PARITY §8.7.

        BIT-IDENTITY. A config that never produces a zero volume never reaches
        the increment or the refusal, so every run that used to be valid stays
        exactly as it was - the determinism gate's reference config carries
        max_lot 1.1617, above one, and cannot reach this branch.

        Refusals are also counted under their own gate_denials key so the
        add-gate trace can name them, next to add_margin_gate."""
        if lot > 0.0:
            return False
        self.zero_volume_orders_refused += 1
        self._deny(key)
        return True

    def _addgate_trace(self, time, state: str, **fields) -> None:
        # NB every call site guards with `_addgate_on(time)` FIRST: the
        # formatted kwargs are built by the caller, so checking the window in
        # here only would pay ~6 string formats per tick per side and turn a
        # 2.5-minute run into a stalled one (measured, core #108).
        body = " ".join(f"{k}={v}" for k, v in fields.items())
        with open(_ADDGATE_TRACE_PATH, "a", encoding="utf-8") as fh:
            fh.write(f"{time} {'BUY ' if self.is_buy else 'SELL'} {state} {body}\n")

    def _first_order_time_gates(self, time) -> bool:
        """Время-часть гейта первого ордера (все предикаты - чистые функции
        времени с минутной/барной гранулярностью). Профиль конвейера сетов
        2026-07-10 (py-spy): эта цепочка съедала ~65% ВСЕГО прогона,
        вычисляясь 40М раз на каждом тике плоской стороны вместо ~200К раз
        по числу минут. Кэш по календарной минуте, ТОЛЬКО при static
        settings (schedule is None): супервизорное расписание подменяет
        self.settings на границах строк, и кэш через смену строки был бы
        источником тонких расхождений - кампании ходят прежним путём."""
        if self.schedule is not None:
            return (
                gating.is_trade_time(self.settings, time)
                and gating.is_trade_time_for_first_order(self.settings, time)
                and self._candle_filter_allows(time)
            )
        minute = self._time_ns(time) // 60_000_000_000
        cached_minute, cached = self._tg_first_cache
        if cached_minute == minute:
            return cached
        # final_grid_date and is_stop_trade_time are NOT part of this
        # conjunction anymore - in the EA both sit AFTER the candle filter
        # (final_stop_trading is the LAST check inside is_can_open_first_
        # order, is_stop_trade_time lives in the outer is_can_open_order
        # tail), so a stop-trade window must not stop the filter from
        # arming its sleeps - see _can_open_first_order's ordering comment.
        allowed = (
            gating.is_trade_time(self.settings, time)
            and gating.is_trade_time_for_first_order(self.settings, time)
            and self._candle_filter_allows(time)
        )
        self._tg_first_cache = (minute, allowed)
        return allowed

    def _first_order_stop_trade_blocked(self, time) -> bool:
        """is_stop_trade_time() for the first-order chain, minute-cached the
        same way the other pure time gates are (schedule path uncached)."""
        if self.schedule is not None:
            return gating.is_stop_trade_time(self.settings, time)
        minute = self._time_ns(time) // 60_000_000_000
        cached_minute, cached = self._tg_fo_stop_cache
        if cached_minute == minute:
            return cached
        blocked = gating.is_stop_trade_time(self.settings, time)
        self._tg_fo_stop_cache = (minute, blocked)
        return blocked

    def _add_level_time_gates(self, time) -> bool:
        """Время-часть гейта доливки (trade_time && !stop_trade_time) -
        тот же минутный кэш, что и у _first_order_time_gates."""
        if self.schedule is not None:
            return (gating.is_trade_time(self.settings, time)
                    and not gating.is_stop_trade_time(self.settings, time))
        minute = self._time_ns(time) // 60_000_000_000
        cached_minute, cached = self._tg_add_cache
        if cached_minute == minute:
            return cached
        allowed = (gating.is_trade_time(self.settings, time)
                   and not gating.is_stop_trade_time(self.settings, time))
        self._tg_add_cache = (minute, allowed)
        return allowed

    def _can_add_level(self, time, spread_points: float, bar_range_pips: float) -> bool:
        if not self.settings.open_positions:
            self._deny("add_supervisor_switch")
            return False
        if self._is_block_work or self._block_work_by_stop_trade:
            self._deny("add_block_work")
            return False
        if not gating.is_min_time_step_valid(self.settings, self.orders[-1].open_time, time):
            self._deny("add_min_time_step")
            return False
        if not self._add_level_time_gates(time):
            self._deny("add_time_window")
            return False
        if not self._is_spread_valid(time, spread_points):
            self._deny("add_spread")
            return False
        if not self._is_vol_valid(time, bar_range_pips):
            self._deny("add_vol")
            return False
        if self._trade_session_closed(time):
            self._deny("add_market_closed")
            return False
        return True

    def _open_first_order(self, time, price) -> bool:
        base = self._base_lot()
        # T-180 п.2: a knee-1 volume of 0.00 is not a small order, it is no
        # order at all. Checked BEFORE the margin gate on purpose - zero
        # volume needs zero margin, so the gate would wave it through.
        if self._refuse_zero_volume(base, "fo_zero_volume"):
            return False
        if not self._margin_gate_allows(time, price, base):
            self._deny("fo_margin_gate")
            return False
        self._basket_ver += 1
        self._costs_ver += 1
        self._cycle_base_lot = base
        self.orders.append(Order(lvl=1, open_price=price, lot=base, open_time=time,
                                  open_contract_size=self.contract_size))
        self._cycle_open_time = time
        self._fuse_realized = 0.0
        self._fuse_realized_deal = 0.0
        self._fuse_closed_count = 0
        self._set_ct_reset(time)
        self._ct_override_active = False
        # T-134: reset age-decay at BASKET BIRTH - a deterministic point both
        # engines pass. The slow loop self-heals via per-tick _update_decay,
        # but the fast engines skip ticks, so a stale True from the previous
        # basket rode into a new YOUNG basket (parity test caught it). NOT
        # reset on _add_level: age persists across adds within one basket.
        self._decay_active = False
        # T-613 stage A: reset the conditional tier gate at BASKET BIRTH, same
        # reason as the decay reset above - the fast engines skip ticks.
        self._age_tier_active = False
        # T-351: the partial-exit lever is reset HERE, at basket BIRTH, and
        # deliberately NOT in _close_all. A basket can end without ever
        # touching _close_all (stop-out, a bite that took the last order,
        # the end of the tape - all of them finish in _close_remnant_cycle),
        # and a lever gone stale there stays armed for every later basket of
        # this side. Birth is the single node all endings lead back to, so
        # _close_all is not touched by this task at all.
        self._reset_partial_exit_state()
        # T-515 (18.10.2026), the same argument for the "Invalid stops" fallback countdown: _close_all resets it for the closes that pass through it, but a basket that
        # ends in _close_remnant_cycle (stop-out, a bite that took the last order, fuse closes, a broker-side close in the live twin) left it armed, and the NEXT basket's
        # knee 1 was force-closed two ticks after its birth as "tp" (the independent critic's repro). Whatever is armed here is stale by definition - a new basket cannot
        # be born while the old one stands - and the new basket's own arming comes AFTER this call (_settle_after_mutation).
        self._tp_invalid_stage = 0
        return True

    def _add_level(self, time, price) -> bool:
        lvl = self._next_level()
        lot = self._lot_for_level(lvl, price)
        # T-180 п.2, and THIS is the site the defect actually lived at: the
        # cap is applied for lvl != 1 only, so a degenerate side opens knee 1
        # normally and then feeds zero-volume knees into the basket forever.
        # Before the margin gate (zero volume passes any margin check), and
        # with NO no_gap fallback of the kind the margin refusal below has -
        # that fallback is the EA's answer to "не достаточно средств"
        # (open_lvl_handler case inc_lot), not to a volume_min rejection, and
        # inventing a second use for it would be exactly the unverified
        # broker-behavior guess ENGINE_PARITY §8.7 is open about.
        if self._refuse_zero_volume(lot, "add_zero_volume"):
            return False
        if not self._margin_gate_allows(time, price, lot):
            # open_lvl_handler case inc_lot: a refused gap-increased lot
            # falls back to the PLAIN martingale lot for the same level
            # (recursion into the no_gap case); no_gap refusals just skip
            # the open - the EA retries на каждом тике, пока условия входа
            # держатся (наблюдаемый спам "Не достаточно средств").
            if self.settings.gap_control != "inc_lot":
                self._deny("add_margin_gate")
                return False
            lot = self._lot_for_level(lvl, price, gap_control="no_gap")
            if not self._margin_gate_allows(time, price, lot):
                self._deny("add_margin_gate")
                return False
        self._basket_ver += 1
        self._costs_ver += 1
        self.orders.append(Order(lvl=lvl, open_price=price, lot=lot, open_time=time,
                                  open_contract_size=self.contract_size))
        self._set_ct_reset(time)
        self._ct_override_active = False
        self._note_depth_after_fill()
        return True

    def _entry_contract_size(self, order: Order) -> float:
        """The rate the ENTRY deal's commission was actually charged at -
        o.open_contract_size when the order carries one (every order opened
        since 2026-07-16), falling back to the engine's current
        contract_size for orders restored from a pre-2026-07-16 checkpoint
        (see orders.py's Order.open_contract_size docstring). A single-
        symbol run's contract_size never moves, so the fallback is exact
        there regardless."""
        return order.open_contract_size if order.open_contract_size is not None else self.contract_size

    def _swap_cost(self, open_time, close_time, lot: float) -> float:
        """Swap for one order's holding period - night-by-night at each
        rollover's own conversion rate when self._swap_rate_at is wired
        (a cross-currency portfolio leg, task #60), otherwise swap_usd()'s
        single current-contract_size snapshot (every other caller,
        bit-identical to before this method existed)."""
        if self._swap_rate_at is not None:
            return swap_usd_by_night(open_time, close_time, lot, self.is_buy, self.point_size,
                                      self._swap_rate_at, self.swap_settings)
        return swap_usd(open_time, close_time, lot, self.is_buy, self.point_size,
                         self.contract_size, self.swap_settings)

    def _conv_day_factor(self, time) -> float:
        """Contemporaneous-over-static conversion ratio for the account-guard
        mark, keyed by CALENDAR DAY (core #108 UPDATE 36).

        The engine's price-floating is marked in USD through the STATIC
        contract (spec.usd_per_unit_per_lot, §8.1) - a snapshot that can sit
        far from the window's real rate (CADCHF Aug-2024: static CHF->USD
        1.2352 vs true 1.1445, +7.9%). The account guards compare that mark
        against the EA's thresholds, so on a cross pair the money guard fired
        at a 7.9%-smaller NATIVE loss than the real EA's - CADCHF_s0's guard
        basket closed 21 min early and booked $250 less loss (the whole
        residual). UPDATE 32's "fires within $1 of MT5" was two engines
        printing ~2661 in DIFFERENT units.

        factor(t) = rate_at(midnight of t's day) / contract_size, where
        rate_at is the same per-rollover conversion closure the swap pricing
        already uses (cross_currency_contract_rate_at, verified against MT5's
        order_calc_profit - §8.3). Day granularity, not per tick: it slots
        into the guard evaluators' existing day-epoch machinery (UPDATE 32),
        keeps the fast walker's affine form exact within a day, and both
        evaluators key on the DAY BOUNDARY so slow==fast stays bit-identical
        no matter which tick triggers the lookup. Intraday rate drift
        (typically <1%) remains the documented residual. 1.0 when no
        conversion feed is wired (USD-profit symbols): zero behavior change.

        conv_mark_hourly (core #108 UPDATE 49): under the per-set flag the key
        moves from calendar DAY to HOUR - the intraday-drift residual (the
        CHFJPY_s5 >$5-at-2450 class) shrinks ~an order of magnitude while
        every evaluator (tick_prelude, portfolio._guard_block, _GuardWalk,
        stop_out's chunk factors) keys on the SAME hour boundary through this
        one method, so slow==fast stays bit-identical under the flag too."""
        if self._swap_rate_at is None:
            return 1.0
        if getattr(self.settings, "guard_conv_frozen", False):
            # core #108 UPDATE 50 - THE EA's actual semantics: layer_market::
            # tick_value() is TOOL_CACHED, i.e. the per-point currency value
            # is captured ONCE at the run's start and FROZEN for the whole
            # pass. Replicate exactly: the factor is the RUN-START rate,
            # keyed 'RUN' so it never steps (slow==fast trivially - the fast
            # walker's affine const carries a constant factor).
            cache = self._conv_factor_cache
            if cache is not None and cache[0] == ("RUN", 0):
                return cache[1]
            t0 = self._rt_times[0] if getattr(self, "_rt_times", None) is not None \
                and len(self._rt_times) else time
            factor = float(self._swap_rate_at(t0)) / self.contract_size
            self._conv_factor_cache = (("RUN", 0), factor)
            return factor
        hourly = getattr(self.settings, "conv_mark_hourly", False)
        unit = "h" if hourly else "D"
        key = int(time.astype(f"datetime64[{unit}]").astype("int64"))
        cache = self._conv_factor_cache
        if cache is not None and cache[0] == (unit, key):
            return cache[1]
        epoch_start = np.datetime64(key, unit).astype("datetime64[ns]")
        factor = float(self._swap_rate_at(epoch_start)) / self.contract_size
        self._conv_factor_cache = ((unit, key), factor)
        return factor

    def _deal_rate_value(self, time, close_price: float, orders) -> float:
        """T-465: the money of `orders` closed at (time, close_price) with every
        DEAL priced at its own USD contract from self._deal_rate_at - how the
        broker settles them, where the static engine uses one contract for the
        whole run.

        Per order: the exit gross and the exit commission at the close deal's
        contract; the entry commission at the ENTRY deal's contract
        (rate_at(open_time) - o.open_contract_size is the static snapshot on this
        path); swap exactly as the static profit already carries it - night by
        night through _swap_rate_at, which on the fast path is USD per rollover
        already (the deal rate stands in only when no swap rate is wired, so the
        nights never stay in static units). Costs round to cents AFTER the
        conversion, the order in which a broker books a USD commission.

        Pure: no state, and no cost-stat side effect (order_cost_usd has one)."""
        rate_at = self._deal_rate_at
        rnd = self.settings.round_costs_to_cents
        c_exit = float(rate_at(time))
        swap_rate = self._swap_rate_at if self._swap_rate_at is not None else rate_at
        total = 0.0
        for o in orders:
            value = ((close_price - o.open_price) if self.is_buy
                     else (o.open_price - close_price)) * c_exit * o.lot
            if self.swap_settings is not None:
                s = swap_usd_by_night(o.open_time, time, o.lot, self.is_buy, self.point_size,
                                      swap_rate, self.swap_settings)
                value += round(s, 2) if rnd else s
            if self.commission_settings is not None:
                c1 = commission_usd(o.lot, o.open_price, float(rate_at(o.open_time)),
                                    self.commission_settings)
                c2 = commission_usd(o.lot, close_price, c_exit, self.commission_settings)
                if rnd:
                    c1, c2 = round(c1, 2), round(c2, 2)
                value += c1
                value += c2
            total += value
        return total

    def _note_fuse_deal(self, time, close_price: float, orders) -> None:
        """T-465: a MID-cycle realization (bite, forced close, fuse bracket)
        valued at its own deal instant - folded into the cycle at its close,
        exactly as its static twin is folded in through _fuse_realized."""
        if self._deal_rate_at is None or self._fuse_realized_deal is None:
            return
        self._fuse_realized_deal += self._deal_rate_value(time, close_price, orders)

    def _cycle_profit_deal(self, time, close_price: float):
        """T-465: profit_deal of the cycle _close_all is closing - its live orders
        at this deal plus the chunks realized earlier at theirs. None when no
        deal rate is wired, or when the earlier chunks are unknown (a carry-over
        state written without them)."""
        if self._deal_rate_at is None or self._fuse_realized_deal is None:
            return None
        return self._deal_rate_value(time, close_price, self.orders) + self._fuse_realized_deal

    def _accrued_open_costs(self, time) -> float:
        """Costs the tester has ALREADY posted for the still-open orders,
        which the engine only realizes at cycle close: every entry deal's
        commission hits the balance the moment it opens (proven by the
        margin-gate probe 2025-01-02 11:01:22 - the $34.81 balance gap was
        exactly the 12 open SELL legs' entry commissions), and accrued
        swap sits on the position and counts into ACCOUNT_EQUITY. Both
        must be visible to the margin gate. Negative = costs. Cached per
        (basket_ver, calendar day): commissions only change with the
        basket, swap only at the ROLLOVER_HOUR=0 date boundary."""
        if not self.orders:
            return 0.0
        day_key = int(time.astype("datetime64[D]").astype("int64"))
        cache = self._accrued_costs_cache
        if cache is not None and cache[0] == self._costs_ver and cache[1] == day_key:
            return cache[2]
        # T-108 (2026-08-19): rounds under round_costs_to_cents like every
        # other cost site, and here it is the docstring above that DEMANDS
        # it - this value claims to be "costs the tester has ALREADY posted".
        # The tester posts money in CENTS (probe-verified, see
        # costs.order_cost_usd), so an unrounded accrual is a balance the
        # account never held, and the margin gate would compare against it.
        # Measured cost of aligning it: ZERO - the determinism gate and the
        # gold storm window are both byte-identical, because the gate only
        # bites when free margin is actually scarce and sub-cent commission
        # residue never decides that. Free correctness, taken.
        rnd = self.settings.round_costs_to_cents
        total = 0.0
        if self.commission_settings is not None:
            for o in self.orders:
                c = commission_usd(o.lot, o.open_price, self._entry_contract_size(o), self.commission_settings)
                total += round(c, 2) if rnd else c
        if self.swap_settings is not None:
            for o in self.orders:
                s = self._swap_cost(o.open_time, time, o.lot)
                total += round(s, 2) if rnd else s
        self._accrued_costs_cache = (self._costs_ver, day_key, total)
        return total

    def _accumulate_cost_split(self, time, close_price: float, orders) -> None:
        """Ядро-5: реализованные издержки раздельно (swap_paid /
        commission_paid). ПЕРЕСЧИТЫВАЕТ те же формулы, что вошли в профит
        через order_cost_usd - профит не трогается (сложение в другом
        порядке дало бы 1-ulp сдвиг), редкие закрытия оплачивают дубль.

        ОКРУГЛЕНИЕ ПОВТОРЯЕТСЯ ЗДЕСЬ ТОЧНО ТАК ЖЕ, как в order_cost_usd:
        своп целиком, комиссия ПОКАЖДОЙ НОГЕ отдельно. Иначе пересчёт
        перестаёт быть пересчётом - 18.08, когда round_costs_to_cents стал
        умолчанием, это вскрылось падением
        test_cost_split_matches_formulas_single_cycle: движок забронировал
        ровные 2.46, а телеметрия отчиталась о 2.4580, и инвариант «профит
        равен пипсам плюс издержки» перестал держаться. Пока флаг был
        выключен по умолчанию, расхождения не существовало и увидеть его
        было негде."""
        rnd = self.settings.round_costs_to_cents
        for o in orders:
            if self.swap_settings is not None:
                s = self._swap_cost(o.open_time, time, o.lot)
                self.swap_paid += round(s, 2) if rnd else s
            if self.commission_settings is not None:
                c1 = commission_usd(o.lot, o.open_price, self._entry_contract_size(o), self.commission_settings)
                c2 = commission_usd(o.lot, close_price, self.contract_size, self.commission_settings)
                if rnd:
                    c1, c2 = round(c1, 2), round(c2, 2)
                self.commission_paid += c1 + c2

    def _pending_margin_reserve(self) -> float:
        """tool_margin::calc_margin's stop-order term in free_check: the
        margin the pending gap-ladder will consume when it fills. Every
        rung sits on the ADVERSE side of the TP-with-new-order line, so
        the EA's is_before_line filter passes them all; the profit term
        of an unfilled stop is zero."""
        return sum(r.lot * r.price for r in self.pending_stops) * self.contract_size / self.account_leverage

    def _margin_gate_allows(self, time, price: float, lot: float) -> bool:
        """The EA's free_check refusal (logic_handler.mqh:1168 / found on
        the XAUUSD day-1 divergence 2026-07-09: the EA refused knee 13 x
        7.74 lots with 'Не достаточно средств' every tick for two minutes,
        the port opened it and the whole trajectory forked). Tester
        formula solved from 9047 EA probe lines to $0.01 on every
        unambiguous one: free = balance + floating(both sides at the
        current tick) - hedged used margin - the new order's margin;
        refuse at <= 0. Live in run_interleaved (exact cross-side formula)
        AND, since 2026-07-16, in sequential/fast single-side runs too via
        make_single_side_free_margin() (a documented per-side
        approximation - see ENGINE_PARITY.md §3/8.1 - no cross-side
        hedging discount, since a single-side run has no other side to
        hedge against) when the caller opts in
        (supervisor_worker.run_one_trial's enable_free_margin_check).
        _free_margin_fn stays None (gate off, bit-identical to every
        pre-2026-07-16 run) unless a caller explicitly wires one on."""
        if self._free_margin_fn is None:
            return True
        free = self._free_margin_fn(self, time, price, lot)
        if self.pending_stops:
            free -= self._pending_margin_reserve()
        return free > 0.0

    def _close_all(self, time, close_price, reason: str | None = None) -> GridCycleResult:
        if _BASKET_TRACE_PATH:
            lots = sum(o.lot for o in self.orders) or 1.0
            wavg = sum(o.lot * o.open_price for o in self.orders) / lots
            with open(_BASKET_TRACE_PATH, "a", encoding="utf-8") as _bfh:
                _bfh.write(
                    f"CLOSE {'BUY ' if self.is_buy else 'SELL'} {time} reason={reason} "
                    f"at {close_price:.5f} levels={len(self.orders)} "
                    f"pendings={len(self.pending_stops)} lots={lots:.2f} "
                    f"wavg={wavg:.5f} tp={self._tp_price(close_price):.5f}\n")
                    # T82 follow-up (2026-08-14): this used to print
                    # tp_pips=? forever - the guarded call named a
                    # take_profit_pips_for() that does not exist on tiers, so
                    # hasattr was always False and the field was a constant
                    # question mark. The TP LEVEL is the whole point of a
                    # close trace: without it "python closed 86 points better"
                    # cannot be split into "overshot the same level further"
                    # and "held a different level". Safe here - the memo is
                    # keyed on _basket_ver, which _close_all bumps on the very
                    # next line, and the whole block is dead unless
                    # NEVOD_BASKET_TRACE is set.
                for o in self.orders:
                    _bfh.write(f"   ORD lvl={o.lvl} lot={o.lot} open={o.open_price:.5f}\n")
                for p in self.pending_stops:
                    _bfh.write(f"   PND lvl={p.lvl} lot={p.lot} price={p.price:.5f}\n")
        self._basket_ver += 1
        self._costs_ver += 1
        profit = sum(
            ((close_price - o.open_price) if self.is_buy else (o.open_price - close_price))
            * self.contract_size * o.lot
            for o in self.orders
        )
        if self.swap_settings is not None or self.commission_settings is not None:
            profit += sum(
                order_cost_usd(
                    o.open_time, time, o.open_price, close_price, o.lot, self.is_buy,
                    self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                    open_contract_size=self._entry_contract_size(o), swap_rate_at=self._swap_rate_at,
                    round_to_cents=self.settings.round_costs_to_cents,
                )
                for o in self.orders
            )
            self._accumulate_cost_split(time, close_price, self.orders)
        # `profit` here is only the LIVE orders' part; fuse/bite chunks in
        # _fuse_realized already hit realized_total at their own moments
        self.realized_total += profit
        # T-465: the same cycle priced deal by deal (None unless a deal rate
        # is wired - the fast worker path only); read before the orders go
        profit_deal = self._cycle_profit_deal(time, close_price)
        open_time = self.orders[0].open_time
        lifetime_hours = float((time - open_time) / np.timedelta64(1, "h"))
        # T-172: lot-seconds, the quantity swap is actually charged on. Each
        # order carries its own lot and its own open time, so a basket that
        # went deep late costs less than one that went deep early - which is
        # exactly what a lifetime-times-final-lot approximation cannot see.
        lot_seconds = float(sum(
            o.lot * ((time - o.open_time) / np.timedelta64(1, "s"))
            for o in self.orders))
        result = GridCycleResult(
            direction=1 if self.is_buy else -1,
            # fuse-bracketed orders that already closed on their own were
            # real levels of this cycle - their count and realized profit
            # belong to it (see _process_fuse_closes)
            levels=len(self.orders) + self._fuse_closed_count,
            open_time=open_time,
            close_time=time,
            lifetime_hours=lifetime_hours,
            profit=profit + self._fuse_realized,
            closed=True,
            close_reason=reason,
            lot_seconds=lot_seconds,
            profit_deal=profit_deal,
        )
        self.orders = []
        # the EA's close_all deletes the side's pending stops with it
        self.pending_stops = []
        # reset_vars() disposes _last_not_open_order_stop too, fired the
        # moment orders_count.all()==0 (logic_handler.mqh:120-122) - a new
        # cycle never inherits a stale retry from the one that just closed.
        self._pending_ladder_retry = None
        # T-515 (18.10.2026): THE BASKET IS GONE, AND SO IS ITS "Invalid stops" FALLBACK. _settle_after_mutation arms _tp_invalid_stage on an add whose
        # fresh take already sits past the market and _tp_and_hit runs it down over the next two ticks. A close that is not that countdown's own (depth,
        # age, money, daily, a guard's close-all, the portfolio's) ends the basket with the countdown armed or half run, and the NEXT basket's first take
        # checks would run out the rest: its knee 1 force-closed two ticks after its birth and booked as "tp" (a cycle with no EA analogue: the EA's armed close
        # timer, if it outlives the basket, fires on the next tick against an EMPTY side - close_all_lvls() returns true at lvl 0, logic_handler.mqh:100-116 and
        # :263-266; reset_vars() does not touch it - so the EA skips one tick of that side and never closes the next basket; ENGINE_PARITY keeps the one-tick
        # difference as a row - and one the fast single-side walk, which never arms the fallback, does not have). The endings that do NOT pass through here (stop-out,
        # a bite that took the last order, fuse closes: _close_remnant_cycle) are covered at BASKET BIRTH in _open_first_order, the node all endings lead back to.
        # _suppress_reopen_once is NOT cleared here: _tp_and_hit sets it BEFORE this method runs and the take branch reads it AFTER, so clearing it
        # would reopen knee 1 on the very tick of the fallback's own close (the GBPJPY #105 case). The flatten and the drains reset both at their own nodes
        # (T-514, T-523 R3). Mirrored in LiveTickGridEngine._close_all (python_bridge/live/engine_live.py); tests/test_t600_close_ends_fallback.py.
        self._tp_invalid_stage = 0
        self._fuse_alive = False
        self._fuse_realized = 0.0
        self._fuse_realized_deal = 0.0
        self._fuse_closed_count = 0
        self._cycle_base_lot = None
        self._last_close_time = time
        # Т80: the depth close is the ONLY thing that arms the re-entry gate.
        # An ordinary TP close must not, or the gate would throttle the
        # healthy rhythm it was never aimed at. The flag is cleared here too,
        # so a basket that closed for any other reason cannot leave it raised.
        self._depth_close_due = False
        if reason == "basket_depth":
            self._depth_gate_time = time
            self._depth_gate_price = close_price
        return result

    def _reopen_after_tp_close(self, fill_idx: int, times, bids, asks,
                               spread_points, bar_range_pips) -> bool:
        """Same-tick reopen after a server-TP basket close. The tester's
        server executes position TPs BEFORE the EA's OnTick for that tick,
        so the EA's tick_handler sees the side already flat and its normal
        first-order flow can open the NEXT cycle's knee 1 on the very close
        tick (real a49bc09e pass, 2025-02-10: the 6-knee SELL TP close and
        the new cycle's knee 1 are both logged at 00:59:16; the port used
        to skip the close tick and reopened at 00:59:18, 0.5 pips lower -
        the seed of the February divergence cascade, found 2026-07-09).

        Applies ONLY to TP closes: module closes (CloseAllOrders_EveryDay,
        close-by-worse-than-_last_tp) return out of the EA's tick_handler
        after close_all_lvls() without reaching the open flow, so those
        paths keep the next-tick semantics."""
        t = times[fill_idx]
        price = asks[fill_idx] if self.is_buy else bids[fill_idx]
        if not self._can_open_first_order(t, spread_points[fill_idx],
                                          bar_range_pips[fill_idx], price):
            return False
        self._open_first_order(t, price)
        return True

    def bite_worst_order(self, time, close_price: float) -> float | None:
        """Port of bite_worst_order (logic_handler.mqh:919-980): close the
        single open order whose REMOVAL brings the remaining basket's
        lot-weighted average price closest to the current market - a cheap
        proxy for "which order, if sacrificed, lets the rest close
        soonest". Realizes like a fuse close (folded into the cycle's
        profit/levels at its eventual close; hits realized_total now).
        Returns the realized amount, or None when there is nothing to bite.
        close_price: the side's close-side market price (bid for a buy
        basket, ask for a sell one)."""
        if not self.orders:
            return None
        best = None
        best_distance = None
        for candidate in self.orders:
            weighted_sum = 0.0
            total_lot = 0.0
            for item in self.orders:
                if item is candidate:
                    continue
                weighted_sum += item.open_price * item.lot
                total_lot += item.lot
            distance = abs(weighted_sum / total_lot - close_price) if total_lot > 0 else 0.0
            if best is None or distance < best_distance:
                best = candidate
                best_distance = distance

        profit = ((close_price - best.open_price) if self.is_buy
                  else (best.open_price - close_price)) * self.contract_size * best.lot
        if self.swap_settings is not None or self.commission_settings is not None:
            profit += order_cost_usd(
                best.open_time, time, best.open_price, close_price, best.lot, self.is_buy,
                self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                open_contract_size=self._entry_contract_size(best), swap_rate_at=self._swap_rate_at,
                round_to_cents=self.settings.round_costs_to_cents,
            )
            self._accumulate_cost_split(time, close_price, (best,))
        self._basket_ver += 1
        self._costs_ver += 1
        self._fuse_realized += profit
        self._note_fuse_deal(time, close_price, (best,))   # T-465, None-wired: no-op
        self.realized_total += profit
        self._fuse_closed_count += 1
        self.orders.remove(best)
        # T-349/T-346: a bite is a REAL position close, so used margin and the
        # side's open lot both change at this instant. Every other mutator
        # samples them through _record_margin; this one did not, and neither
        # does either caller (the single-symbol prelude or portfolio._guard_block),
        # unlike the guard-close branch standing right beside them. The curves
        # therefore kept the bitten order's notional and lot for the rest of the
        # run - and when the bite took the LAST order, nothing would ever zero
        # them again. margin_curve feeds stop_out.py's combined_margin and the
        # hedged-margin rule, plus hourly_curves["margin_close"] from which the
        # capital floor takes its margin peak; lot_curve feeds the hedged rule's
        # overlap term. A phantom lot understates the margin level and overstates
        # the floor at the same time.
        self._record_margin(time)
        if not self.orders and not self.pending_stops:
            # the bite took the basket's last order - the cycle is over
            # (the EA's stats writer sees the basket close the same way)
            self._close_remnant_cycle(time, reason="bite")
        return profit

    def _force_close_order(self, order: Order, time, close_price: float,
                           reason: str = "stop_out") -> float:
        """Server-side liquidation of ONE position (stop-out / end-of-test
        force close): realizes exactly like a bite/fuse close - the amount
        folds into the cycle's eventual profit, realized_total moves now,
        and taking the last order closes the remnant cycle."""
        profit = ((close_price - order.open_price) if self.is_buy
                  else (order.open_price - close_price)) * self.contract_size * order.lot
        if self.swap_settings is not None or self.commission_settings is not None:
            profit += order_cost_usd(
                order.open_time, time, order.open_price, close_price, order.lot, self.is_buy,
                self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                open_contract_size=self._entry_contract_size(order), swap_rate_at=self._swap_rate_at,
                round_to_cents=self.settings.round_costs_to_cents,
            )
            self._accumulate_cost_split(time, close_price, (order,))
        self._basket_ver += 1
        self._costs_ver += 1
        self._fuse_realized += profit
        self._note_fuse_deal(time, close_price, (order,))   # T-465, None-wired: no-op
        self.realized_total += profit
        self._fuse_closed_count += 1
        self.orders.remove(order)
        if not self.orders and not self.pending_stops:
            self._close_remnant_cycle(time, reason=reason)
        return profit

    def _floating_pnl(self, close_side_price: float) -> float:
        if not self.orders:
            return 0.0
        return sum(
            ((close_side_price - o.open_price) if self.is_buy else (o.open_price - close_side_price))
            * self.contract_size * o.lot
            for o in self.orders
        )

    def _open_cycle_snapshot(self, time=None, close_price=None):
        """time/close_price: the last processed tick. When given, the
        snapshot carries its end-of-data mark-to-market P&L (incl. accrued
        swap/commission, same cost model as _close_all) - the amount the
        real tester REALIZES into its reported profit when it force-closes
        whatever is still open at the end of a pass. Without them the live
        remainder has no mark and only the chunks realized mid-cycle are
        carried (0.0 when there were none - the old placeholder). closed
        stays False either way, so every closed-cycle statistic is
        unaffected."""
        if not self.orders:
            return None
        profit = 0.0
        lifetime_hours = 0.0
        profit_deal = None
        if time is not None and close_price is not None:
            profit = self._floating_pnl(close_price)
            if self.swap_settings is not None or self.commission_settings is not None:
                profit += sum(
                    order_cost_usd(
                        o.open_time, time, o.open_price, close_price, o.lot, self.is_buy,
                        self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                        open_contract_size=self._entry_contract_size(o), swap_rate_at=self._swap_rate_at,
                    round_to_cents=self.settings.round_costs_to_cents,
                    )
                    for o in self.orders
                )
            lifetime_hours = float((time - self.orders[0].open_time) / np.timedelta64(1, "h"))
            # T-465: the hanging basket force-closed at the END-OF-DATA deal's
            # rate (and each entry at its own), not at the rate it opened at.
            # T-501: the live orders at this deal PLUS the chunks realized
            # earlier at theirs - the very expression _close_all books; None
            # when no deal rate is wired or the earlier chunks are unknown.
            profit_deal = self._cycle_profit_deal(time, close_price)
        # T-501 (30.09.2026): the pieces of THIS cycle already realized
        # mid-cycle - a fuse bracket (_process_fuse_closes), a T-351 partial
        # exit or a forced close (_force_close_order), an account-guard bite
        # (bite_worst_order) - sit in _fuse_realized and hit realized_total at
        # their own instants. _close_all and _close_remnant_cycle fold them into
        # the cycle record; this snapshot did not, so a cycle still open at the
        # end of the data lost them, and report.compute_metrics'
        # net_profit_liquidation (= net_profit + the open snapshots' profit)
        # lost them with it: -3.2..-3.7 percent of |npl| on AUDCAD pe_at5_n1_tp0
        # over 1-3 months of real ticks (FINDINGS T-496.1). Outside the
        # time-guard on purpose: a realized chunk is money whether or not the
        # live remainder is marked. tests/test_t501_open_cycle_snapshot.py.
        profit += self._fuse_realized
        if _BASKET_TRACE_PATH:
            # T82 follow-up (2026-08-14): the basket trace logged CLOSES only,
            # so the one basket that matters most - the one still HANGING when
            # the window ends - never appeared in it. On XAUUSD 2023-04..07
            # that single basket carries the entire remaining py-vs-tester gap
            # (mark -5 069.98 against the tester's price-only -5 250.34 on the
            # SAME ladder, opened the same second), and there was no way to see
            # whether its entry prices, its closing mark or its swap nights
            # differ. Same OPEN/ORD shape as the CLOSE record so one parser
            # reads both. Diagnostic only - dead unless NEVOD_BASKET_TRACE is
            # set, and it computes nothing the snapshot did not already compute.
            price_part = self._floating_pnl(close_price) if close_price is not None else 0.0
            with open(_BASKET_TRACE_PATH, "a", encoding="utf-8") as _bfh:
                _bfh.write(
                    f"OPEN {'BUY ' if self.is_buy else 'SELL'} {time} reason=hang "
                    f"at {close_price if close_price is not None else float('nan'):.5f} "
                    f"levels={len(self.orders)} pendings={len(self.pending_stops)} "
                    f"lots={sum(o.lot for o in self.orders):.2f} "
                    f"price_part={price_part:.5f} profit={profit:.5f}\n")
                for o in self.orders:
                    _bfh.write(f"   ORD lvl={o.lvl} lot={o.lot} open={o.open_price:.5f} "
                               f"opened={o.open_time}\n")
        return GridCycleResult(
            direction=1 if self.is_buy else -1,
            # T-501: the same depth _close_all reports (and _filled_depth
            # counts) - the knees a fuse/bite/partial exit already closed were
            # real levels of this cycle
            levels=len(self.orders) + self._fuse_closed_count,
            open_time=self.orders[0].open_time,
            close_time=None,
            lifetime_hours=lifetime_hours,
            profit=profit,
            closed=False,
            # T-172: an OPEN basket accrues swap too - and the hang is where
            # that cost is largest, so leaving it None here would blind the
            # measurement exactly where it matters most.
            # РЕВЬЮ 31.08 (п.3.1): расчёт ОБЯЗАН стоять под той же охраной
            # time is not None, что profit и lifetime_hours - первая
            # редакция писала его прямо в return, и заявленный док-строкой
            # вызов БЕЗ времени падал в numpy (None минус datetime64). Тест
            # на пробой депозита стоял красным 35 часов. Поле Optional -
            # None и означает "времени не было".
            lot_seconds=(float(sum(
                o.lot * ((time - o.open_time) / np.timedelta64(1, "s"))
                for o in self.orders)) if time is not None else None),
            profit_deal=profit_deal,
        )

    # ------------------------------------------------------------------
    # op_stop pending-ladder machinery (task #19) - see module docstring.
    # ------------------------------------------------------------------

    def _correct_price(self, value: float) -> float:
        """layer::correct_price = NormalizeDouble(value, digits).

        `round()` НЕ является его портом, и это стоило T-091: питон округляет
        двоичное число банковски (к чётному), терминал - десятичное
        представление в 15 значащих цифр половиной ОТ НУЛЯ. Совпадают они
        везде, кроме окрестности середины, а уровень безубытка на золоте
        садится ровно на середину. Замер у самого терминала и сверка порта -
        engine/mql_math.py. Флаг пер-конфиг и по умолчанию ВЫКЛЮЧЕН: правило
        касается каждой цены, поэтому пересдача эталона детерминизма -
        решение оператора, а не побочный эффект.
        """
        if self.settings.mt5_price_rounding:
            return normalize_double(value, self._price_digits)
        return round(value, self._price_digits)

    def _min_distance_from_market(self, spread_pts: float) -> float:
        """layer_market::min_distance_from_open_price_p. STOPS_LEVEL and
        FREEZE_LEVEL are both 0 on this broker's EURUSD (logged by
        entry_point.mqh; SymbolSpec in task #18 will make the assumption
        explicit), so only the fallback branch is ported: max(2x current
        spread, max_spread), where max_spread is the EA's PRE-MULTIPLIED
        MaxSpread*bit_multiplier (defines.mqh:844) - i.e. input 50 means
        500 points here, not 50. The 2026-07-09 a49bc09e knee-7 root
        cause: treating it as raw points put the gap anchor 45 pips too
        close to the market, flipping a market-order add (real EA, fill
        @1.08951) into a pending-ladder rung (fill @1.08861 7s later) on
        the 2025-04-02 tariff night."""
        return max(spread_pts * 2.0, float(self.settings.max_spread * self._bit_mult)) * self.point_size

    def _is_gap(self, distance: float, step: float) -> bool:
        """calc_gap::is_gap - a level-cross only becomes a GAP when the
        overshoot past the designed step clears GapMinPips (or the percent
        variant when GapMinPips is 0)."""
        if self.settings.gap_min_pips != 0:
            return distance - step >= self._pips_to_price(self.settings.gap_min_pips)
        return distance - step >= step / 100.0 * self.settings.gap_min_percent

    def _all_order_count(self) -> int:
        return len(self.orders) + len(self.pending_stops)

    def _filled_depth(self) -> int:
        """The basket's depth AS THE CYCLE WILL REPORT IT.

        Deliberately the same expression _close_all() puts into
        GridCycleResult.levels, and deliberately NOT _all_order_count(): that
        one adds pending rungs and measures the ladder CEILING. The Т80 knee k
        is chosen from the depth-toxicity table built out of cycles[].levels,
        so the trigger has to count the way the table counts or the same k
        means two different things in the config and in the acceptance report.
        """
        return len(self.orders) + self._fuse_closed_count

    def _note_depth_after_fill(self) -> None:
        """Т80: arm the depth close if this side's basket reached knee k.

        Called from EVERY path that raises the filled-order count, not just
        the ordinary ladder add: a gap-ladder pending rung fill runs in a
        `while` loop and can take a basket from knee 10 to knee 15 inside ONE
        tick - which is precisely the case the rule exists for. Hence `>= k`
        rather than `== k`, and hence the call site is the fill, not the add.
        """
        k = self.settings.close_basket_at_level
        if k and self.orders and self._filled_depth() >= k:
            self._depth_close_due = True

    def _session_hours_between(self, t0, t1, cap_hours: float) -> float:
        """Hours of the SYMBOL'S OWN trading time between two instants.

        Wall clock is wrong for a re-entry gate: armed Friday evening, a 24 h
        wall-clock gate expires Saturday evening with the market shut and
        holds nothing on Monday - the silent-hole class T82 just closed.

        Cheap by construction: the walk stops the moment `cap_hours` is
        reached, so an armed-but-unsatisfied gate costs a handful of
        iterations per tick no matter how many months it has been armed.

        Saturday and Sunday are dropped whole, on top of the intraday closed
        windows. A broker that trades Sunday evening therefore makes this
        count LOW, i.e. the gate holds slightly LONGER than asked - the safe
        direction for a gate whose whole job is not to re-enter too early.
        Recorded in ENGINE_PARITY as a known approximation, not as exact.
        """
        m0 = int(self._time_ns(t0) // 60_000_000_000)
        m1 = int(self._time_ns(t1) // 60_000_000_000)
        if m1 <= m0:
            return 0.0
        need = cap_hours * 60.0
        closed = self._trade_closed_windows or ()
        total = 0.0
        day, cur = m0 // 1440, m0
        while cur < m1 and total < need:
            seg_end = min((day + 1) * 1440, m1)
            # 1970-01-01 was a Thursday; with Monday=0 that makes weekday(d)
            # = (d + 3) % 7, so 5 and 6 are Saturday and Sunday.
            if (day + 3) % 7 < 5:
                a, b = cur - day * 1440, seg_end - day * 1440
                open_min = b - a
                for s, e in closed:
                    open_min -= max(0, min(e, b) - max(s, a))
                total += max(0, open_min)
            cur, day = seg_end, day + 1
        return total / 60.0

    def _maybe_close_by_depth(self, time, close_side_price: float) -> bool:
        """Т80: drain an armed depth close. True when the basket was closed.

        `self.cycles` is a shared attribute of both engines, so this one
        helper serves the reference tick loop and the vectorized one alike -
        the trigger fires at a FILL, which is a state-transition point the
        vectorized run() already stops at, so it cannot sail past it.
        """
        if not self._depth_close_due:
            return False
        if not self.orders:                       # closed by something else first
            self._depth_close_due = False
            return False
        self.cycles.append(
            self._close_all(time, close_side_price, reason="basket_depth"))
        self._record_margin(time)
        return True

    # --- T-351: partial exit from the basket (NEVOD-ONLY) ---------------

    def _reset_partial_exit_state(self) -> None:
        """Every partial-exit attribute back to its birth value.

        CALLED AT BASKET BIRTH (_open_first_order), NOT in _close_all. A
        basket can end WITHOUT ever passing through _close_all - a stop-out
        liquidation, a bite that took the last order and the end of the tape
        all finish through _close_remnant_cycle - and a lever reset only in
        _close_all would stay armed with a retired ladder floor and then
        quietly mis-number and mis-anchor every later basket of this side.
        Birth is the one node every ending leads back to.
        """
        for name, value in PARTIAL_EXIT_STATE_INIT:
            setattr(self, name, value)

    def _partial_exit_anchor(self, price: float) -> float:
        """The ladder anchor, pushed back to the deepest rung this basket
        EVER held. Identity while the lever is off (the floor is None).

        WHY IT EXISTS - the trap that would otherwise make the lever a cost
        pump. _force_close_order removes the deepest orders, so without this
        the add anchor jumps up to the shallowest surviving knee and the
        distance to the market is instantly several steps: the ladder
        re-buys the very knees just sold, one per tick, at the market price,
        paying the spread every time and reducing nothing. Holding the
        anchor at the high-water rung means the ladder grows again only when
        price moves one more step BEYOND the deepest knee ever held, which
        is what leaving the rest to lead breakeven actually requires.
        """
        f = self._partial_exit_floor_price
        if f is None:
            return price
        return min(price, f) if self.is_buy else max(price, f)

    def _partial_exit_level(self, lvl: int) -> int:
        """The level number a new rung takes, never re-using one the partial
        exit has retired. Identity while the lever is off (floor lvl 0).

        THE THREE DEPTHS THAT STOP AGREEING AFTER A DRAIN, and the choice
        made for each: the LIVE count falls by n and is what the predicate
        reads (_partial_exit_arms says why); _filled_depth does NOT fall,
        because _force_close_order books the knees as closed - so the cycle
        keeps reporting the depth it really reached and the depth-toxicity
        table keeps counting the way it always did; the LEVEL ASSIGNMENT
        keeps the high-water number, so tier step and tier lot go on
        climbing and a re-add after a drain is a NEW deeper knee, not a
        cheaper copy of the one just sold.
        """
        f = self._partial_exit_floor_lvl
        return lvl if lvl > f else f + 1

    def _partial_exit_deadline(self):
        """The instant the AGE arm can first fire, or None when that arm is
        off or has nothing to anchor on. Same shape and same reason as
        _decay_deadline: the fast engines skip ticks, so a time-driven arm
        has to be expressible as a deadline or it fires late.
        """
        h = self.settings.partial_exit_after_hours
        if h <= 0.0 or self.settings.partial_exit_close_deepest <= 0:
            return None
        anchor = self._partial_exit_last_time
        if anchor is None:
            anchor = self._cycle_open_time
        if anchor is None:
            return None
        return anchor + np.timedelta64(int(round(h * 3600.0)), "s")

    def _partial_exit_arms(self, time) -> bool:
        """The tick predicate: should the deepest knees come off NOW?

        PURE, and it holds NO LATCH - it reads state and settings and writes
        nothing. Armed on the TICK and not at a fill on purpose. A
        fill-armed version would never meet a closed session (there are no
        fills inside a trade break), so its break gate would be decoration
        rather than a gate; worse, it could not fire at all on the case the
        whole lever exists for - a basket parked at the ladder ceiling that
        goes weeks without a new fill.

        DEPTH HERE IS THE LIVE ORDER COUNT, deliberately not _filled_depth.
        That one counts closed knees too (it is what GridCycleResult.levels
        reports and what the depth-toxicity table is built from) and
        therefore never falls after a drain: a predicate written on it would
        stay true for the rest of the basket life and strip it to a single
        order, which is a full ejection under another name. On the live
        count the rule reads as it was meant - hold at most
        partial_exit_at_level minus one open knees, and whenever the ladder
        grows past that, take the deepest off again.

        The AGE arm re-anchors at the last drain for the same reason: an age
        counted from birth forever would also stay true after one drain.
        """
        s = self.settings
        n = s.partial_exit_close_deepest
        if n <= 0:
            return False
        if len(self.orders) <= n:
            # a drain that would EMPTY the basket is refused: that is a full
            # ejection under another name, and it is measured elsewhere
            return False
        by_depth = (s.partial_exit_at_level > 0
                    and len(self.orders) >= s.partial_exit_at_level)
        dl = self._partial_exit_deadline()
        by_age = dl is not None and time >= dl
        if s.partial_exit_require_both:
            return by_depth and by_age
        return by_depth or by_age

    def _maybe_partial_exit(self, time, close_side_price: float) -> bool:
        """The ONE entry point of the "T-351 slot" - after the money close,
        before the take, in both step loops and in the single-side walk. True
        when anything was closed.

        T-514 put the risk-off DRAIN (mode H) in this same slot rather than
        beside it: it is the same act - the outermost knees come off at market
        through _force_close_order, the ladder floor holds, the take of THIS
        tick is the post-exit one - and a second call site would be a fourth
        place that the vectorized walks have to be taught. The T-351 drain
        runs first, UNCHANGED (_maybe_partial_exit_t351 is the old body,
        byte for byte); the risk-off drain then sees the basket it left. With
        both levers off this is two comparisons and nothing else.

        The T-351 master switch is tested HERE, inline, and not only inside
        _maybe_partial_exit_t351 (whose first act is the same test through
        _partial_exit_arms): this runs once per tick in the reference loop, and
        a call that is certain to return False is the whole cost of a lever that
        is off. The two spellings are one condition - _partial_exit_arms answers
        False for n <= 0.
        """
        s = self.settings
        fired = False
        if s.partial_exit_close_deepest > 0:
            fired = self._maybe_partial_exit_t351(time, close_side_price)
        if s.riskoff_keep_lots > 0.0:
            fired = self._maybe_riskoff_drain(time, close_side_price) or fired
        if fired:
            # T-523 (R3): A DRAIN ENDS THE OLD TAKE'S "Invalid stops" FALLBACK.
            # _settle_after_mutation arms _tp_invalid_stage on an add whose fresh
            # take already sits past the market (a negative level-1 correction
            # does that on deep adds) and _tp_and_hit runs the countdown down over
            # the next two ticks. A drain - T-351's depth arm or the risk-off
            # mode H - fires on exactly the tick after the add that made the
            # book heavy, i.e. with that countdown half run, and it REPLACES the
            # take: _force_close_order bumps _basket_ver and the virtual line is
            # recomputed for the survivors at this same instant. The countdown
            # belonged to a take that no longer exists, yet it force-closed the
            # survivors one tick later at market, booked as "tp" (-11.6 against
            # -1.96 on the review's scene). Same cure, same two lines and same
            # reason as the flatten (_maybe_riskoff_flatten, second
            # T-514 commit): _suppress_reopen_once is the same machine's second
            # flag, stranded when a trade break refuses the fallback's forced
            # close, and would suppress the same-tick reopen of the NEXT basket.
            #
            # THE CONTRACT, AND WHY NOT THE OTHER ONE. The alternative, "re-decide
            # the survivors' take" (arm a fresh countdown when their new take is
            # itself past the market, as an add does), was rejected: the drain
            # sits BEFORE _tp_and_hit in the tick while _settle_after_mutation
            # runs AFTER it, so an arm made here would be consumed by this very
            # tick's _tp_and_hit and the forced close would land one tick EARLIER
            # than an add-armed one - a new cadence nobody measured. Nothing is
            # lost by the reset: a survivor take that is already crossed is
            # closed by the ordinary compare on this same tick (the modify
            # rejection a real implementation would meet is the UNVERIFIED row
            # "the survivors' take after a drain" of ENGINE_PARITY). One node
            # for both drains: _maybe_partial_exit_t351 stays byte for byte.
            self._tp_invalid_stage = 0
            self._suppress_reopen_once = False
        return fired

    def _maybe_partial_exit_t351(self, time, close_side_price: float) -> bool:
        """Drain the deepest knees while the predicate holds. True when
        anything was closed.

        IDEMPOTENT BY CONSTRUCTION: it drains to a FIXPOINT, so the
        predicate is false when it returns and a second call on the same
        tick does nothing. That is exactly what lets the vectorized engines
        evaluate it once per interval instead of once per tick and still
        agree with the reference loop. A basket CAN hold more than the
        arming depth - the drain may have been refused by a trade break, or
        the basket arrived from a carry-over snapshot - and then the
        fixpoint settles it inside one tick instead of dribbling one batch
        per tick, which is also the reading of the rule that does not depend
        on the tick cadence.

        THE TRADE-BREAK GATE IS NOT DECORATION HERE. This is a MARKET close
        of several positions at once - the same family as the depth close,
        the money close and the bite of T-349 - and the venue refuses market
        orders inside the trade break of the symbol with Market closed.
        Because the predicate is a STATE and not a price crossing, a basket
        sitting at the ceiling over a weekend WOULD otherwise be drained at
        a price the venue never quoted. The refusal is counted under its own
        gate_denials key and the drain lands on the first in-session tick.

        BROKER-SIDE REJECTION OF THE CLOSE ITSELF IS NOT MODELED and cannot
        be verified - see the T-351 row in ENGINE_PARITY.
        """
        if not self._partial_exit_arms(time):
            return False
        if self._trade_session_closed(time):
            self._deny("partial_exit_market_closed")
            return False
        fired = False
        while self._partial_exit_arms(time):
            n = self.settings.partial_exit_close_deepest
            victims = sorted(self.orders, key=lambda o: o.lvl)[-n:]
            deepest = victims[-1]
            if deepest.lvl > self._partial_exit_floor_lvl:
                self._partial_exit_floor_lvl = deepest.lvl
                self._partial_exit_floor_price = deepest.open_price
            for order in victims:
                # realizes exactly like a bite: the amount folds into the
                # cycle eventual profit, realized_total moves now, and the
                # knee stays counted in the cycle levels figure
                self._force_close_order(order, time, close_side_price,
                                        reason="partial_exit")
            self._partial_exit_count += 1
            self._partial_exit_last_time = time
            fired = True
        if fired:
            # a real position close moves used margin and the side open lot
            # at this instant - the curve lesson T-349 paid for at the bite,
            # where a phantom lot understated margin and overstated the
            # capital floor at the same time
            self._record_margin(time)
        return fired

    def _pe_candidate(self, times, start: int, hi: int) -> int:
        """First tick index in [start, hi) at which the "T-351 slot" can act -
        the partial-exit predicate (T-351) or the risk-off DRAIN (T-514) - or
        hi when neither can inside that window. The walks call this and only
        this for the slot, exactly as they call _maybe_partial_exit for its
        action.

        The T-351 half is the old body, unchanged (_pe_candidate_t351). The
        risk-off half is asked only on a side in drain mode (keep > 0), and is
        bounded by what the first half already found: anything past it is not
        this window's business."""
        s = self.settings
        # the T-351 master switch inline, as in _maybe_partial_exit: the old
        # body answers hi for n <= 0 as its first act, so this is the same
        # condition without the call
        c = self._pe_candidate_t351(times, start, hi) if s.partial_exit_close_deepest > 0 else hi
        if s.riskoff_keep_lots > 0.0:
            r = self._riskoff_candidate(times, start, c, True)
            if r < c:
                c = r
        return c

    def _pe_candidate_t351(self, times, start: int, hi: int) -> int:
        """First tick index in the window that starts at start and ends
        before hi at which the partial-exit predicate CAN be true, or hi
        when it cannot inside that window.

        PURE. The vectorized walks bound their skips with it - a tick-armed
        predicate is otherwise the one thing an interval walk can sail past.
        A false positive is harmless (the visited tick simply does nothing,
        exactly as a per-tick engine would); a false negative is impossible,
        because the only two ways the predicate turns true are a fill, which
        ends an interval anyway, and the age deadline, which is right here.
        """
        s = self.settings
        if s.partial_exit_close_deepest <= 0 or start >= hi:
            return hi
        if len(self.orders) <= s.partial_exit_close_deepest:
            return hi
        if self._partial_exit_arms(times[start]):
            return start
        dl = self._partial_exit_deadline()
        if dl is None:
            return hi
        idx = int(times.searchsorted(dl, side="left"))
        if idx < start:
            idx = start
        return idx if idx < hi else hi

    # --- T-514: SELECTIVE RISK-OFF (NEVOD-ONLY) -------------------------------
    #
    # A causal per-day gate (settings.riskoff_windows, [start, end) windows in
    # the tape's own clock) AND a heavy book on THIS side - live open volume
    # >= settings.riskoff_book_lots - make the side perform ONE reaction:
    #
    #   mode F  (riskoff_keep_lots == 0) FLATTEN: the whole side closes at
    #           market through _close_all, cycle close_reason "riskoff". It
    #           sits AFTER the take and the age close in both step loops, so a
    #           basket that can close on its target this tick closes on it.
    #           The grid restarts through the ordinary flat-side flow on the
    #           NEXT tick (a module close has no same-tick reopen).
    #   mode H  (riskoff_keep_lots > 0) DRAIN: the outermost knees (by level)
    #           close until the open volume is <= keep, never the last order -
    #           that would be a flatten under another name. It sits in the
    #           T-351 slot (see _maybe_partial_exit) and reuses the T-351
    #           machinery whole: _force_close_order, the ladder high-water
    #           floor (so the adds do not re-buy the knees just sold - without
    #           it the lever would be a cost pump), the _fuse_realized /
    #           _fuse_closed_count accounting, _record_margin.
    #
    # THE PREDICATE IS A PURE STATE and holds no latch. Mode H does not need
    # the T-351 fixpoint "while the predicate holds": its target is keep, below
    # the trigger, so one drain ends with volume <= keep < book and the
    # predicate is false until new knees (deeper than the floor) make the book
    # heavy again. Nothing here has to be carried over a fold boundary besides
    # the ladder floor, which already rides in PARTIAL_EXIT_STATE_INIT.
    #
    # EVALUATION POINTS. The reference loop asks at every tick; the walks need
    # only the ticks where the predicate can turn true: the first tick of a
    # gate window (the book already heavy), and every fill inside a window (the
    # book becoming heavy) - see _riskoff_candidate. A reaction the trade break
    # refused is retried on every tick until the session opens or the window
    # closes.
    #
    # BROKER-SIDE REJECTION IS NOT MODELED AND CANNOT BE VERIFIED, exactly as
    # for the depth close, the money close and the T-351 drain: no EA performs
    # these closes, so no Tester agent log of them exists. Both reactions close
    # their positions at ONE tick's market price; stops- and freeze-level
    # distance, requotes and partial fills of the batch are not modeled. The
    # trade-break gate IS modeled. Marked UNVERIFIED in ENGINE_PARITY, owner
    # T-514. NOT AVAILABLE LIVE (engine_live refuses the fields).
    #
    # TWO ACCOUNTING BIASES THE LAB MUST KNOW ABOUT (CORE_LOG, T-514) - the
    # engine exposes `riskoff_events` so they can be corrected, and fixes
    # neither: a drained chunk's realized loss reaches the equity BALANCE only at
    # its cycle's close (equity.py / stop_out._realized_balance_curve), while
    # the floating curve drops the knee at the drain tick - optimistic; and a
    # flatten tick records its floating BEFORE the close while the cycle's
    # close_time is that same tick - the loss is counted twice at that one tick
    # - pessimistic.

    #: float-noise guard for the lot comparisons. Lots live on a 0.01 grid, so
    #: a real difference is at least 0.005; 1e-9 only absorbs the last bit of a
    #: float sum (0.1 + 0.2 != 0.3).
    _RISKOFF_EPS = 1e-9

    def _riskoff_volume(self) -> float:
        """The side's live open volume in lots: the lots summed as INTEGER
        units of the volume grid and divided once. A float sum such as 0.07 +
        0.10 + 0.15 + 0.18 lands one bit away from 0.5 and flips a >= against
        a threshold typed as 0.5; integer units over the scale give the double
        nearest the exact decimal sum, which is what such a threshold IS."""
        scale = 10 ** self.settings.lot_exp
        return sum(round(o.lot * scale) for o in self.orders) / scale

    def _riskoff_heavy(self) -> bool:
        """The book is heavy: live open volume >= riskoff_book_lots. A flat
        side is never heavy."""
        return bool(self.orders) and (
            self._riskoff_volume() >= self.settings.riskoff_book_lots - self._RISKOFF_EPS)

    def _riskoff_gate_on(self, time) -> bool:
        """The gate: is `time` inside one of the riskoff_windows. One bisect
        over windows parsed once (engine/riskoff.py)."""
        return riskoff.compiled(self.settings.riskoff_windows).on(riskoff.time_ns(time))

    def _riskoff_drain_victims(self) -> list:
        """The knees mode H would close NOW, deepest first: the outermost by
        level until the open volume is <= keep - and never the last order, so a
        keep below the first knee's lot leaves that knee rather than emptying
        the basket (an empty basket is mode F's job, selected by keep == 0).
        Empty when the volume is already at or below keep."""
        s = self.settings
        scale = 10 ** s.lot_exp
        ordered = sorted(self.orders, key=lambda o: o.lvl)
        units = sum(round(o.lot * scale) for o in ordered)
        victims = []
        k = len(ordered)
        while k > 1 and units / scale > s.riskoff_keep_lots + self._RISKOFF_EPS:
            o = ordered[k - 1]
            victims.append(o)
            units -= round(o.lot * scale)
            k -= 1
        return victims

    def _riskoff_armed(self, time, drain: bool) -> bool:
        """Gate on AND book heavy, for the side's own mode (drain = H, else F).
        The cheap tests come first: a side that is off, or in the other mode,
        costs two comparisons."""
        s = self.settings
        if s.riskoff_book_lots <= 0.0 or (s.riskoff_keep_lots > 0.0) != drain:
            return False
        return bool(self.orders) and self._riskoff_gate_on(time) and self._riskoff_heavy()

    def _riskoff_note(self, time, kind: str, lots_before: float, lots_after: float,
                      pnl: float) -> None:
        """Count one reaction and record it for the run payload (riskoff_stats).
        `pnl` is the money THIS reaction realized (the move of realized_total
        across it): for a flatten the live knees' part of the cycle, for a drain
        the chunk - the cycle record carries the sum, the event carries the
        piece, which is exactly what the two accounting biases need. The time is
        str() of the tick time, the form a cycle's close_time has, so a flatten
        joins its cycle on string equality."""
        if kind == "flatten":
            self.riskoff_fired_flatten += 1
        else:
            self.riskoff_fired_drain += 1
            self.riskoff_drained_lots += lots_before - lots_after
        self.riskoff_events.append([str(time), "buy" if self.is_buy else "sell", kind,
                                    float(lots_before), float(lots_after), float(pnl)])

    def _maybe_riskoff_flatten(self, time, close_side_price: float) -> bool:
        """Mode F: close the WHOLE side at market while the gate is on and the
        book is heavy. True when the basket was closed.

        Same family as _maybe_close_by_age and the money close - a module close
        at the tick's own market price, no delay model, no same-tick reopen -
        and the same venue gate: a market close inside the symbol's trade break
        is refused ([Market closed]) and counted under "riskoff_market_closed";
        the predicate is a state, so it simply fires on the first in-session
        tick if the gate is still on. The event's lots_after is 0.0 and its pnl
        is the live knees' part of the cycle - chunks an earlier drain already
        realized have events of their own. The side is left flat in EVERY
        respect, the basket's "Invalid stops" fallback state included (see the
        reset after the close)."""
        s = self.settings
        if s.riskoff_book_lots <= 0.0 or s.riskoff_keep_lots > 0.0:
            return False
        if not self._riskoff_armed(time, False):
            return False
        if self._trade_session_closed(time):
            self._deny("riskoff_market_closed")
            return False
        lots = self._riskoff_volume()
        realized0 = self.realized_total
        self.cycles.append(self._close_all(time, close_side_price, reason="riskoff"))
        # The basket is gone, and so must be its "Invalid stops" fallback
        # (independent review of T-514, concern 2). _settle_after_mutation arms
        # _tp_invalid_stage on an add whose fresh take already sits past the
        # market - and a negative level-1 take correction does that on deep
        # adds - while _tp_and_hit runs it down over the next two ticks and
        # nothing else clears it: neither _close_all nor basket birth resets it.
        # This close happens on exactly the tick after the add that made the
        # book heavy, i.e. with the fallback armed or half run down; left so, it
        # would force-close the NEXT basket's first knee a tick after its birth
        # (a cycle with no EA analogue, which the fast single-side walk - it
        # never arms the fallback - does not have, so the engines would part).
        # _suppress_reopen_once belongs to the same machine: _tp_and_hit sets it
        # when the fallback fires, the take branch consumes it on the spot, and
        # a trade break that refused that take close strands it, to suppress
        # the same-tick reopen of an unrelated later basket. Both go back to the
        # values of a flat side. The age close, the depth, money and daily
        # closes and the guards' close-all end a basket the same way and leave
        # the same hole open (CORE_LOG T-514); they are not touched here.
        self._tp_invalid_stage = 0
        self._suppress_reopen_once = False
        self._record_margin(time)
        self._riskoff_note(time, "flatten", lots, 0.0, self.realized_total - realized0)
        return True

    def _maybe_riskoff_drain(self, time, close_side_price: float) -> bool:
        """Mode H: close the outermost knees until the open volume is <= keep
        while the gate is on and the book is heavy. True when anything was
        closed. Called from _maybe_partial_exit, i.e. from the T-351 slot.

        The ladder floor is set from the DEEPEST victim exactly as the T-351
        drain sets it, and for the same reason (see _partial_exit_anchor). The
        T-351 counters (_partial_exit_count / _partial_exit_last_time) are NOT
        touched: they drive the T-351 age arm and its post-exit take factor,
        and a risk-off drain must neither re-anchor the one nor scale the
        other - the survivors keep the take they had. The trade-break gate is
        the same as everywhere in this family."""
        s = self.settings
        if s.riskoff_book_lots <= 0.0 or s.riskoff_keep_lots <= 0.0:
            return False
        if not self._riskoff_armed(time, True):
            return False
        victims = self._riskoff_drain_victims()
        if not victims:
            return False
        if self._trade_session_closed(time):
            self._deny("riskoff_market_closed")
            return False
        lots_before = self._riskoff_volume()
        deepest = victims[0]
        if deepest.lvl > self._partial_exit_floor_lvl:
            self._partial_exit_floor_lvl = deepest.lvl
            self._partial_exit_floor_price = deepest.open_price
        realized0 = self.realized_total
        for order in victims:
            self._force_close_order(order, time, close_side_price, reason="riskoff")
        # the same curve lesson as the T-351 drain (T-349): a real position
        # close moves used margin and the side's open lot at this instant
        self._record_margin(time)
        self._riskoff_note(time, "drain", lots_before, self._riskoff_volume(),
                           self.realized_total - realized0)
        return True

    def _riskoff_candidate(self, times, start: int, hi: int, drain: bool) -> int:
        """First tick index in [start, hi) at which the risk-off reaction of
        the given mode (drain = H, else F) CAN act, or hi when it cannot inside
        that window. PURE.

        Between two visited ticks the book does not change - volume rises only
        at a fill, which ends an interval, and falls only through a reaction -
        so inside one window the predicate can turn true in exactly two ways:
        an add makes the book heavy while the gate is open (an interval ends
        there and the next call, which sees the new book, returns start), or
        the gate OPENS on a book that is already heavy, which is what this
        locates: the first tick at or after the next window start. A window
        start that falls where the tape has no tick lands on a tick outside
        every window - a false positive, harmless (the visited tick does
        nothing and the next call looks past it); a false negative is
        impossible. A reaction the trade break refused stays armed, so the
        next call returns start again and the retry runs per tick."""
        s = self.settings
        if (start >= hi or s.riskoff_book_lots <= 0.0
                or (s.riskoff_keep_lots > 0.0) != drain or not self.orders):
            return hi
        if not self._riskoff_heavy():
            return hi
        if drain and not self._riskoff_drain_victims():
            return hi
        clock = riskoff.compiled(s.riskoff_windows)
        t0 = riskoff.time_ns(times[start])
        if clock.on(t0):
            return start
        nxt = clock.next_start(t0)
        if nxt is None:
            return hi
        idx = int(times.searchsorted(np.datetime64(nxt, "ns"), side="left"))
        return idx if idx < hi else hi

    def _money_close_trigger(self, time):
        """T-151: the close-side PRICE at which the basket's floating profit
        NET of the full closing costs reaches close_basket_at_floating_money
        (X, account currency). None when the lever is off or the basket is
        empty.

        net(p, t) = _floating_pnl(p) + sum_o order_cost_usd(o.open_time, t,
        o.open_price, p, o.lot, ...) - the EXACT model _close_all realizes,
        so a close fired at the trigger books >= X (a TAKE, X > 0) or <= X
        (a STOP, X < 0) by construction, with the usual first-crossing
        overshoot PAST the trigger: the close happens at the crossing tick's
        own price, which on a gap can sit arbitrarily far beyond it (this is
        a model, not a broker - no guaranteed stop is claimed). The
        _correct_price rounding of the trigger itself (below) can also leave
        the booked figure a cent short of |X|. net is
        affine in p except for the per-deal cent rounding of the exit
        commission, so the price is recovered the same way take_profit.py's
        tp_level_without_loss inverts money to price (affine inversion),
        plus ONE refinement iteration against the exact rounded net (the
        T-091 precedent: cents move a breakeven line by half a gold point).

        Cached per (costs_ver, calendar day) like _accrued_costs_cache:
        commissions only change with the basket, swap steps the threshold
        at the ROLLOVER_HOUR=0 date boundary. The fast engines bound their
        candidate searches by that same day boundary, so slow and fast
        always read the same cached value. Direction: for a BUY basket net
        grows with p, for a SELL it falls - which side of the trigger fires
        the close is NOT decided here but by _money_close_dir_buy(), because
        a NEGATIVE X is a STOP and flips the comparison (T-242). The
        inversion itself is sign-agnostic: it solves net(p) = X for p, and
        X < 0 simply puts the root on the losing side of the basket."""
        x = self.settings.close_basket_at_floating_money
        if x == 0.0 or not self.orders:
            return None
        day_key = int(time.astype("datetime64[D]").astype("int64"))
        cache = self._money_close_cache
        if cache is not None and cache[0] == self._costs_ver and cache[1] == day_key:
            return cache[2]
        rnd = self.settings.round_costs_to_cents
        contract = self.contract_size
        total_lot = sum(o.lot for o in self.orders)
        weighted = sum(o.lot * o.open_price for o in self.orders)
        # price-independent cost part: accrued swap to `time` + entry
        # commissions (both rounded exactly like order_cost_usd books them)
        fixed = 0.0
        if self.swap_settings is not None:
            for o in self.orders:
                s = self._swap_cost(o.open_time, time, o.lot)
                fixed += round(s, 2) if rnd else s
        # exit-commission slope: commission_usd is -abs(lot*contract*p*pct/100),
        # i.e. exactly -k*p for positive prices (rounding handled by the
        # refinement pass below)
        k = 0.0
        if self.commission_settings is not None:
            for o in self.orders:
                c1 = commission_usd(o.lot, o.open_price, self._entry_contract_size(o),
                                    self.commission_settings)
                fixed += round(c1, 2) if rnd else c1
            k = total_lot * contract * self.commission_settings.percent_of_notional / 100.0
        # affine inversion of net(p) = X (see docstring for the two forms)
        if self.is_buy:
            denom = contract * total_lot - k
            if denom <= 0.0:
                return None
            p0 = (x + contract * weighted - fixed) / denom
        else:
            denom = contract * total_lot + k
            if denom <= 0.0:
                return None
            p0 = (contract * weighted + fixed - x) / denom
        # one refinement iteration against the EXACT (cent-rounded) net at p0
        net0 = self._floating_pnl(p0)
        if self.swap_settings is not None or self.commission_settings is not None:
            net0 += sum(
                order_cost_usd(
                    o.open_time, time, o.open_price, p0, o.lot, self.is_buy,
                    self.point_size, contract, self.swap_settings, self.commission_settings,
                    open_contract_size=self._entry_contract_size(o), swap_rate_at=self._swap_rate_at,
                    round_to_cents=rnd,
                )
                for o in self.orders
            )
        slope = denom if self.is_buy else -denom
        trig = self._correct_price(p0 + (x - net0) / slope)
        self._money_close_cache = (self._costs_ver, day_key, trig)
        return trig

    def _money_close_dir_buy(self) -> bool:
        """T-242: the EFFECTIVE comparison direction of the money close -
        True means "fire at close_side_price >= trigger", False means "<=".

        X > 0 is a money TAKE and keeps the basket's own direction (a BUY
        takes profit on a rising bid). X < 0 is a money STOP and flips it:
        the trigger price then lies on the LOSING side of the basket, so
        ">= trigger" would be true from the very first tick and the basket
        would close at once - measured before this existed, one week of
        EURUSD at X = -50 gave 58 618 trades against the base's 7. The flip
        is the whole lever: dir_buy = is_buy XOR (X < 0).

        X == 0 never reaches here (_money_close_trigger returns None), so
        the lever-off path is bit-identical to the pre-T-242 engine."""
        return self.is_buy != (self.settings.close_basket_at_floating_money < 0.0)

    def _maybe_close_by_money(self, time, close_side_price: float) -> bool:
        """T-151: close the basket when the money trigger price is crossed.
        True when the basket was closed. Shared by the reference loop and
        the fast engines' visited-tick steps, like _maybe_close_by_depth.
        The venue gate mirrors the TP path: a market close inside the
        symbol's trade break is rejected ([Market closed]) and retried, so
        the cross simply is not a trigger on such a tick.
        T-242: the direction comes from _money_close_dir_buy(), not from
        is_buy - a negative threshold is a STOP and compares the other way."""
        trigger = self._money_close_trigger(time)
        if trigger is None:
            return False
        dir_buy = self._money_close_dir_buy()
        hit = (close_side_price >= trigger) if dir_buy else (close_side_price <= trigger)
        if not hit:
            return False
        if self._trade_session_closed(time):
            self._deny("money_market_closed")
            return False
        self.cycles.append(
            self._close_all(time, close_side_price, reason="basket_money"))
        self._record_margin(time)
        return True

    def _close_by_age_deadline(self):
        """Момент, когда корзина становится подлежащей закрытию по возрасту.

        Форма ровно та же, что у дедлайна затухания T-134 (_decay_deadline), и
        это НАМЕРЕННО: два возрастных рычага, меряющих возраст по-разному, стали
        бы ловушкой для следующего читателя. Возраст КАЛЕНДАРНЫЙ, от первого
        колена; ленивый numpy timedelta, чтобы единица времени принадлежала
        numpy, а не рукам - на этом T-134 уже обжигался.
        """
        n = self.settings.close_basket_at_age_hours
        if n <= 0.0 or not self.orders:
            return None
        return self.orders[0].open_time + np.timedelta64(int(round(n * 3600.0)), "s")

    def _maybe_close_by_age(self, time, close_side_price: float) -> bool:
        """T-362: закрыть корзину рынком, когда ей исполнилось столько-то часов.

        ЗАЧЕМ ЭТО ЗАВЕДЕНО. Заказ оператора 20.09: у висяка есть цена, которой
        счёт по самой корзине не видит - он БЛОКИРУЕТ СТОРОНУ, а у стороны жива
        не больше одной корзины. Пока не было поля закрытия по возрасту, у
        кампании сжатия цели (T-362) не было и контрольной руки "тупое закрытие
        в том же возрасте", а без неё вердикт читается наизнанку: измеряется не
        мягкость выхода, а сам запрет пересиживать. Этот класс ошибки уже стоил
        двух ног из пяти в T-351.

        ГЕЙТ ТОРГОВОГО ПЕРЕРЫВА ОБЯЗАТЕЛЕН, и это не украшение: закрытие рынком
        внутри перерыва символа отвергается площадкой ([Market closed]), как у
        тейка, у денежного закрытия и у частичного выхода. Семейство рыночных
        закрытий мимо общего гейта названо в T-349, и эта ветка в него входит.

        ПОРЯДОК В ЦИКЛЕ ВЫБРАН СОЗНАТЕЛЬНО: вызов стоит ПОСЛЕ разрешения тейка.
        Если корзина на этом же тике может закрыться по цели, она закрывается по
        цели - отдавать прибыль ради возраста незачем, а дедлайн никуда не
        денется и сработает на следующем тике.
        """
        deadline = self._close_by_age_deadline()
        if deadline is None or time < deadline:
            return False
        if self._trade_session_closed(time):
            self._deny("age_market_closed")
            return False
        self.cycles.append(
            self._close_all(time, close_side_price, reason="basket_age"))
        self._record_margin(time)
        return True

    def _depth_gate_blocks(self, time, open_side_price: float) -> bool:
        """Т80 re-entry gate: True while this side may not open a new basket.

        Only ever armed by a depth close, and only on the side that took it -
        the opposite side is never touched (the healthy side was hit once
        already in fold7, where buys closed 471 cycles while the sell hung).

        Both conditions are ANDed when both are configured: OR would let the
        delay expire the retracement requirement instead of adding to it.
        """
        if self._depth_gate_time is None:
            return False
        s = self.settings
        if s.reopen_after_depth_close_hours > 0:
            open_hours = self._session_hours_between(
                self._depth_gate_time, time, s.reopen_after_depth_close_hours)
            if open_hours < s.reopen_after_depth_close_hours:
                return True
        if s.reopen_after_depth_close_steps > 0 and self._depth_gate_price is not None:
            step = self._pips_to_price(tiers.grid_step_pips(s, 1))
            need = step * s.reopen_after_depth_close_steps
            # a SELL basket drowned upward, so its retracement is price coming
            # back DOWN from the close price, and vice versa for a BUY
            # T-600 E2 (18.10.2026): the two signs were the other way round - the gate released after a FURTHER ADVERSE move of `need` (a BUY basket
            # closed at depth waited for the price to FALL another `need`), the add logic's distance pattern copied without the negation, while the
            # design (docs/tasks/Т80_проектное_решение, decisions 4-5), the settings docstring and the comment above all say retracement. Nobody ran with the
            # gate armed (no champion, no live bot, no lab script), so no verdict moves; tests/test_t600_e2_depth_gate_retracement.py pins the direction.
            moved = ((open_side_price - self._depth_gate_price) if self.is_buy
                     else (self._depth_gate_price - open_side_price))
            if moved < need:
                return True
        # both satisfied - disarm so the gate cannot re-block later
        self._depth_gate_time = None
        self._depth_gate_price = None
        return False

    def _next_level(self) -> int:
        """The next level number to assign to a new order/pending rung -
        max(existing lvls) + 1, NOT _all_order_count() + 1 (task #105,
        2026-07-18 follow-up to the _build_gap_ladder fix this replaces).
        The two agree whenever every lvl 1..N is in use exactly once, but
        a rapid run of successive gap-ladder rebuilds (confirmed for real:
        BUY GBPJPY 2025-01-02, price oscillating right at the is_gap
        threshold for ~15 seconds straight, ~40 rebuilds) can leave a
        PERMANENT hole (a rung built, then discarded unfilled by the NEXT
        rebuild before it ever touched) while a LATER lvl has already
        filled - at that point orders+pending_stops UNDERCOUNTS the true
        maximum lvl in use, and _all_order_count()+1 can reassign an
        already-filled order's own lvl to a brand new rung, same failure
        mode the previous fix closed for the single-hole case but not
        this multi-rebuild one. max() is robust regardless of how many
        holes have accumulated."""
        existing = [o.lvl for o in self.orders] + [p.lvl for p in self.pending_stops]
        # T-351: identity while the partial exit is off - the floor lvl is 0
        # and nothing was ever retired. With the lever on, a level the drain
        # retired is never handed out again (see _partial_exit_level).
        return self._partial_exit_level((max(existing) if existing else 0) + 1)

    def _deepest_price(self) -> float:
        """layer_order::get_max().open_price - pendings included (they are
        always the grid's continuation when present... except right after a
        deeper-than-the-ladder market add, where the deepest MARKET order
        wins; lvl order settles it either way)."""
        if self.pending_stops and (not self.orders or self.pending_stops[-1].lvl > self.orders[-1].lvl):
            price = self.pending_stops[-1].price
        else:
            price = self.orders[-1].open_price
        # T-351: identity while the partial exit is off (the floor is None)
        return self._partial_exit_anchor(price)

    def _has_fuse_orders(self) -> bool:
        return any(o.fuse_tp is not None for o in self.orders)

    def _pending_machinery_live(self) -> bool:
        # _fuse_alive is a maintained flag, NOT a per-call scan - this is
        # called once per outer loop iteration and the genexpr was ~7% of
        # a whole run (py-spy 2026-07-08); refreshed wherever fuse-bracketed
        # orders are created or removed.
        return bool(self.pending_stops) or self._fuse_alive or self._pending_ladder_retry is not None

    def _resolve_add_trigger(self, time, open_side_price: float, spread_pts: float) -> None:
        """open_lvl_handler's add path: an ordinary cross opens ONE market
        order at the MARKET price of the fill tick (exactly one per tick,
        like the EA - the old engine opened whole chains at theoretical
        level prices in a single tick; 2026-07-08 design decision); a
        genuine is_gap() event places the pending ladder instead."""
        last_price = self._deepest_price()
        step = self._pips_to_price(tiers.grid_step_pips(self.settings, self._next_level()))
        distance = (last_price - open_side_price) if self.is_buy else (open_side_price - last_price)

        if self.settings.gap_control == "op_stop" and self._is_gap(distance, step):
            if self._build_gap_ladder(time, open_side_price, spread_pts, last_price, step):
                return
            if self._pending_ladder_retry is not None:
                # order_operation_process refused a rung (margin) -
                # open_lvl_handler returns false with NO no_gap fallback
                # (logic_handler.mqh:443-450) - do nothing else this tick,
                # _service_pending_ladder_retry() drives the retry from here.
                return

        # THE EA'S need_aligment GATE, ported 2026-08-16 (T-085). The old
        # condition here was "an add succeeded and any pending exists", which
        # is looser than the EA's and made python re-align on EVERY add:
        #
        #   logic_handler.mqh:175-187
        #     need_aligment = gap_control == op_stop
        #                     && orders_count.stop() > 0
        #                     && layer_order::get_max().is_order_stop();
        #     if ( open_lvl_handler(...) ) {
        #         if ( need_aligment && layer_order::get_max().is_order() ) {
        #             process_order_stop_aligment( orders_count );
        #
        # i.e. the DEEPEST member of the layer must have BEEN a pending before
        # the add and BECOME a filled order after it. Measured on the storm
        # window: both sides move rung #2 to 4358.26 at 01:38:22 and agree,
        # after which every later knee opened deeper than that rung, so the
        # EA's gate never opened again and it held 4358.26 for 36 days. Python
        # came back twice and slid the rung to 4358.24 and then 4358.18 -
        # arithmetic that falls straight out of the supervisor schedule moving
        # grid_step (302 -> 304 -> 310) under a pair whose spacing had already
        # been normalised. The shift FORMULA was never the difference; the
        # frequency was.
        deepest_was_pending = bool(self.pending_stops) and (
            not self.orders or self.pending_stops[-1].lvl > self.orders[-1].lvl)
        if self._add_level(time, open_side_price) and self.pending_stops:
            deepest_is_order_now = self.orders[-1].lvl > self.pending_stops[-1].lvl
            if deepest_was_pending and deepest_is_order_now:
                # logic_handler.mqh:186 writes the latch HERE as well, and to
                # ZERO when the alignment fails - see _align_pending_stops for
                # why that zero branch cannot be reached in this port.
                self._last_order_stop_count = (
                    len(self.pending_stops) if self._align_pending_stops(time) else 0)

    def _build_gap_ladder(self, time, open_side_price: float, spread_pts: float,
                           trigger_last_price: float, trigger_step: float) -> bool:
        """logic_handler.mqh case op_stop: ladder of pendings from the last
        MARKET order down(/up) to an adjusted end price pulled min-distance
        + GapMinDistanceFromMarket back from the market, tier-stepped,
        capped by GapMaxStopOrders, then shifted whole so the last rung
        sits exactly on the adjusted price. Returns False when the adjusted
        price no longer clears is_gap (caller falls back to a plain market
        add).

        WHAT A PREVIOUS LADDER'S RUNGS DO HERE (fixed 2026-08-16, T-084).
        This used to replace `pending_stops` WHOLESALE, on the claim that
        "the EA re-generates and UPDATES existing tickets to the new prices
        - same net state". A real log refuses that claim: on the storm
        window the tester held #168 (sell stop 0.02 at 4358.26, placed at
        the FIRST gap) and #355 (the second gap's rung) in the market at the
        same second, and #168 lived to `order canceled due end of test`.

        logic_handler.mqh:395-431 says why, and the split is by DEPTH, not
        by age:
          * `LIST_LAST_INDEX_OF(opened_orders, ..., item.is_order())` finds
            the deepest FILLED order. Everything deeper than it is the
            current ladder: `generate_list_order_for_open` re-derives those
            rungs and `LIST_JOIN ... left.lvl == right.lvl` re-points the
            SAME tickets (order_operation_type_update). Same net state - the
            old claim was true for these and only these;
          * everything SHALLOWER than it is out of that join's reach. Those
            tickets are simply left on the market, and they keep counting
            against MaxOpenOrders, because the EA's start level is
            `orders_count.all() + 1` counted over the members up to and
            including that deepest filled order.

        Dropping the shallow survivors is what freed a slot and let python
        open a knee the EA does not: the storm window's hanging basket had a
        HOLE at lvl 2 and a top at lvl 16 with max_open_orders=15, worth
        -5 124.91 of a -5 170.69 gap. Full account: CORE_LOG.md, 2026-08-16."""
        dist = self._min_distance_from_market(spread_pts) \
            + self._pips_to_price(self.settings.gap_min_pips_from_market)
        adjusted = open_side_price + dist if self.is_buy else open_side_price - dist

        distance_adj = (trigger_last_price - adjusted) if self.is_buy else (adjusted - trigger_last_price)
        if not self._is_gap(distance_adj, trigger_step):
            return False

        current = self.orders[-1].open_price
        if _LADDER_TRACE_PATH:
            _ladder_trace(
                f"{time} {'BUY ' if self.is_buy else 'SELL'} GAP from {trigger_last_price:.3f} "
                f"to {open_side_price:.3f} step {trigger_step:.3f} mindist {dist:.3f} "
                f"adjusted {adjusted:.3f} | orders={len(self.orders)} "
                f"pendings={len(self.pending_stops)} next_lvl={self._next_level()} "
                # was `len(self.orders) + 1`, which stopped being the EA's
                # start level the moment survivors began to count (T-084):
                # on the storm window it printed 14 where the tester logged
                # "Отложенный ордер №15". A diagnostic that names the wrong
                # number is worse than one that prints nothing.
                f"ea_start_lvl={len(self.orders) + sum(1 for p in self.pending_stops if p.lvl < self.orders[-1].lvl) + 1}")
        # Split by DEPTH against the deepest FILLED order, exactly as
        # logic_handler.mqh:395-415 does (see this method's docstring):
        # shallower rungs are live tickets nobody touches, deeper rungs are
        # the current ladder and get re-derived below.
        deepest_filled_lvl = self.orders[-1].lvl
        survivors = [p for p in self.pending_stops if p.lvl < deepest_filled_lvl]
        # The EA's start level is `orders_count.all() + 1` counted over the
        # members UP TO AND INCLUDING the deepest filled order: the survivors
        # DO hold their numbers, the deeper rungs give theirs back to be
        # reused. Task #105 replaced this count with _next_level()
        # (max(lvl)+1) to stop a DISCARDED rung's number being handed out
        # twice - with the discard itself gone that ratchet is not needed
        # here, and it was pushing the ladder one number past the EA on every
        # rebuild.
        # ...but NOT the count alone. The EA can use a pure count because its
        # lvl IS a price rank, recomputed every re-sort, so count and maximum
        # are the same number and holes cannot exist. Python stores lvl at
        # creation, and a hole opens whenever a member LEAVES: a stop-out, a
        # bite, a server-side surprise close. Then the count points BELOW a
        # number already in use - measured, not feared: the live chaos test
        # (seed 1) produced orders=[lvl 4] with a surviving rung at lvl 3, a
        # count-only start of 3, and therefore TWO rungs numbered 3. The live
        # twin pairs old tickets to rungs by lvl, so the duplicate silently
        # swallowed one ticket and leaked it as an orphan in the broker's book.
        # max() keeps #105's invariant - no number is ever handed out twice -
        # and is identical to the count whenever the members are hole-free,
        # which is every case the EA itself can reach.
        used = [o.lvl for o in self.orders] + [p.lvl for p in survivors]
        lvl = max(len(self.orders) + len(survivors) + 1, max(used) + 1)
        end_lvl = self.settings.max_open_orders
        if self.settings.gap_max_order_stop != 0:
            end_lvl = min(end_lvl, lvl + self.settings.gap_max_order_stop - 1)

        rungs: list[PendingStop] = []
        while lvl <= end_lvl:
            step_i = self._pips_to_price(tiers.grid_step_pips(self.settings, lvl))
            d = (current - adjusted) if self.is_buy else (adjusted - current)
            if d < step_i:
                break
            current = current - step_i if self.is_buy else current + step_i
            # T-180 п.2: a pending rung is a real broker ticket - it is placed
            # with a volume, and a 0.00 one is rejected on volume_min at
            # PLACEMENT, not at fill. Stop the ladder here rather than skip the
            # rung: the lot along a ladder never grows with depth once the cap
            # bites (it is min(martingale, max_lot x base), a constant), so the
            # first zero rung means every deeper rung is zero too. A degenerate
            # side therefore builds NO ladder at all, `if not rungs` below
            # returns False, and the caller falls back to the plain market add -
            # which refuses on the same grounds. One verdict, two paths.
            rung_lot = self._lot_for_level(lvl)
            if self._refuse_zero_volume(rung_lot, "ladder_zero_volume"):
                break
            rungs.append(PendingStop(lvl=lvl, price=current, lot=rung_lot))
            lvl += 1

        if not rungs:
            return False

        shift = (rungs[-1].price - adjusted) if self.is_buy else (adjusted - rungs[-1].price)
        for r in rungs:
            r.price = r.price - shift if self.is_buy else r.price + shift

        if _LADDER_TRACE_PATH:
            for r in rungs:
                step_r = self._pips_to_price(tiers.grid_step_pips(self.settings, r.lvl))
                _ladder_trace(f"{time}   rung #{r.lvl} price {r.price:.3f} "
                              f"lot {r.lot:.3f} step {step_r:.3f}")

        # margin gate on rung PLACEMENT (order_operation_type_open path,
        # logic_handler.mqh:646): each rung passes free_check with the
        # already-accepted rungs' margin reserved. The first refusal is
        # exactly logic_handler.mqh:443-450's order_operation_process
        # failure: list_order_open is abandoned right there (every rung
        # AFTER the refused one is never even attempted - permanently lost
        # for this gap event, not just delayed), but the refused rung ITSELF
        # is kept as _last_not_open_order_stop and retried on later ticks at
        # the identical price (_service_pending_ladder_retry()) until it
        # either succeeds or price moves past it. Confirmed firing for real
        # in scripts/_diag_xau6_agentlog.log (a margin-stress XAUUSD pass,
        # pending #19 refused repeatedly right before a stop-out).
        if self._free_margin_fn is not None:
            reserved = 0.0
            kept: list[PendingStop] = []
            for idx, r in enumerate(rungs):
                if self._free_margin_fn(self, time, r.price, r.lot) - reserved <= 0.0:
                    self._pending_ladder_retry = rungs[idx]
                    break
                kept.append(r)
                reserved += (r.lot * r.price * self.contract_size / self.account_leverage
                             * (self._conv_day_factor(time) if _INRUN_CONV else 1.0))
            if not kept:
                # NOT `pending_stops = []`: the shallow survivors are live
                # tickets, and a margin refusal on the NEW ladder does not
                # cancel them.
                return False
            rungs = kept

        self._basket_ver += 1
        self._costs_ver += 1
        # survivors FIRST: pending_stops is read as lvl-ascending elsewhere
        # (_deepest_price takes [-1]), and every survivor is shallower than
        # every new rung by construction.
        self.pending_stops = survivors + rungs
        self._set_ct_reset(time)
        self._ct_override_active = False
        return True

    def _service_pending_ladder_retry(self, time, open_side_price: float,
                                       close_side_price: float, spread_pts: float) -> bool:
        """logic_handler.mqh:139-168 (_last_not_open_order_stop): a gap-ladder
        rung refused by order_operation_process (task #107 - a margin
        refusal, confirmed for real in scripts/_diag_xau6_agentlog.log) is
        retried UNCHANGED on every following tick - not rebuilt, and the
        deeper rungs beyond it stay permanently lost (see _build_gap_ladder,
        they were never even attempted) - until either the retry succeeds or
        price crosses past the rung's own price (is_price_better), at which
        point it's abandoned for good and the SAME tick falls through to
        ordinary add processing (the MQL abandon branch has no `return`,
        unlike the still-pending/just-succeeded branch which always does).
        Returns True when this tick's add-logic was entirely consumed by
        (a retry of) this state - the caller must do nothing else this
        tick, matching tick_handler's unconditional `return` there."""
        r = self._pending_ladder_retry
        if r is None:
            return False
        reached_or_passed = (open_side_price == r.price) or not (
            (open_side_price <= r.price) if self.is_buy else (open_side_price >= r.price)
        )
        if reached_or_passed:
            self._pending_ladder_retry = None
            return False
        if self._margin_gate_allows(time, r.price, r.lot):
            self._pending_ladder_retry = None
            self.pending_stops.append(r)
            self._basket_ver += 1
            self._costs_ver += 1
            self._set_ct_reset(time)
            self._ct_override_active = False
            tp_now = self._tp_price(close_side_price)
            self._refresh_pending_brackets(tp_now, spread_pts)
        return True

    def _process_pending_fills(self, time, open_side_price: float) -> bool:
        """Terminal-side stop-order execution: rungs fill DEEPEST-first as
        the price recovers toward the grid (buy-stops above the market fill
        bottom-up on a rising ask). Touch fills at the rung's own price; a
        tick that jumped past fills at the tick's price - the worse of the
        two, the tester's own semantics (2026-07-08 design decision)."""
        if self._trade_session_closed(time):
            # T82: a pending stop rung is an order resting AT the venue; a
            # closed trade session fills nothing. Deferred, not deleted -
            # the rung fills on the first in-session tick that still touches
            # it, at the same worse-of-two price as always.
            # INFERRED, NOT LOG-VERIFIED (see ENGINE_PARITY §5): task #107's
            # rejection census found no pending FILL attempt inside a break,
            # in either direction.
            self._deny("pending_market_closed")
            return False
        filled = False
        while self.pending_stops:
            rung = self.pending_stops[-1]
            hit = (open_side_price >= rung.price) if self.is_buy else (open_side_price <= rung.price)
            if not hit:
                break
            fill_price = max(rung.price, open_side_price) if self.is_buy \
                else min(rung.price, open_side_price)
            self.pending_stops.pop()
            order = Order(
                lvl=rung.lvl, open_price=fill_price, lot=rung.lot, open_time=time,
                fuse_tp=rung.tp if rung.beyond_tp_line else None,
                fuse_sl=rung.sl if rung.beyond_tp_line else None,
                open_contract_size=self.contract_size,
            )
            # keep self.orders lvl-ascending (== depth order): later fills
            # come from SHALLOWER rungs and must land before earlier ones
            pos = len(self.orders)
            while pos > 0 and self.orders[pos - 1].lvl > order.lvl:
                pos -= 1
            self.orders.insert(pos, order)
            if order.fuse_tp is not None:
                self._fuse_alive = True
            filled = True

        if filled:
            self._basket_ver += 1
            self._costs_ver += 1
            # T-085: NO alignment here any more. A rung fills at the VENUE,
            # between the EA's ticks - the EA cannot see it happen and does
            # not align on it. It notices later, in its final `else` branch,
            # by the _last_order_stop_count latch, and only if the deepest
            # member of the layer is a FILLED order by then. That is
            # _maybe_align_on_idle(), called from _step_tick.
            # KNOWN REMAINING DIVERGENCE, named rather than quietly widened:
            # the ct reset below still happens on the FILL, whereas the EA
            # resets its timer only inside that later else branch. Moving it
            # is a bigger behavioural change than T-085 asks for.
            self._set_ct_reset(time)
            self._ct_override_active = False
            # the loop above can fill SEVERAL rungs on one tick - this is the
            # path that takes a basket from knee 10 straight past k
            self._note_depth_after_fill()
        return filled

    def _align_pending_stops(self, time=None) -> bool:
        """generate_list_order_stop_for_aligment(): wherever a market order
        sits immediately deeper than a run of pendings, shift that run so
        the spacing from the market order to its pending neighbour equals
        the tier step at the market order's lvl (a slipped fill or a
        deeper-than-ladder market add propagates its offset to the
        remaining rungs).

        RETURNS process_order_stop_aligment()'s boolean, which the EA uses to
        set its _last_order_stop_count latch. Its MQL semantics, and they are
        not the obvious ones: TRUE when there was NOTHING to align (the early
        `if (!GC_CHECK_PTR(need_aligment)) return true;`), and FALSE only when
        the BROKER refused at least one of the modify operations.

        SO THIS ALWAYS RETURNS TRUE HERE, and that is a modelling gap being
        named rather than hidden: python does not model order-modify
        rejections at all, so the EA's `... ? orders_count.stop() : 0` failure
        branch - which ZEROES the latch and thereby re-arms the second
        alignment on the next tick - is UNREACHABLE in this port. Per
        CLAUDE.md's standing rule on unverified broker-refusal assumptions
        this is a liability, not a simplification: T-107 already holds a real
        [Invalid stops] modify rejection on EURUSD, where stops_level is 0 and
        the refusal was supposed to be impossible."""
        self._basket_ver += 1
        self._costs_ver += 1
        if not self.pending_stops or not self.orders:
            return True
        combined: list[tuple[int, float, PendingStop | None]] = \
            [(o.lvl, o.open_price, None) for o in self.orders] \
            + [(p.lvl, p.price, p) for p in self.pending_stops]
        combined.sort(key=lambda t: t[0])

        i = len(combined) - 1
        while i > 0:
            lvl_i, price_i, stop_i = combined[i]
            _, price_prev, stop_prev = combined[i - 1]
            if stop_i is not None or stop_prev is None:
                i -= 1
                continue
            step = self._pips_to_price(tiers.grid_step_pips(self.settings, lvl_i))
            distance = (price_prev - price_i) if self.is_buy else (price_i - price_prev)
            shift = self._correct_price(distance - step)
            if shift == 0.0:
                i -= 2
                continue
            j = i - 1
            while j >= 0 and combined[j][2] is not None:
                rung = combined[j][2]
                was = rung.price if _LADDER_TRACE_PATH else 0.0
                rung.price = rung.price - shift if self.is_buy else rung.price + shift
                if _LADDER_TRACE_PATH:
                    _ladder_trace(f"{time} {'BUY ' if self.is_buy else 'SELL'} ALIGN "
                                  f"#{rung.lvl} {was:.3f} -> {rung.price:.3f}")
                combined[j] = (combined[j][0], rung.price, rung)
                j -= 1
            i = j
        return True

    def _maybe_align_on_idle(self, time) -> None:
        """logic_handler.mqh:226-234 - the EA's SECOND alignment call site.

        It lives in the final `else`: the tick opened/added nothing AND the ct
        timer did not elapse. All six conditions are ported literally, because
        the whole of T-085 is that python used to have NONE of them and
        aligned on every pending fill instead - on the storm window that moved
        rung #2 twice more (4358.26 -> 4358.24 -> 4358.18) while the real EA
        held 4358.26 for 36 days.

        The one condition that is NOT ported is named here rather than passed
        over in silence: `layer_symbol::trade_mode(CURRENT_SYMBOL) ==
        trade_mode_type_full`. tick_core's header says trade_mode transitions
        are deliberately not simulated (tester-irrelevant), so in this port
        that clause is identically TRUE. If a symbol were ever run in
        close-only or disabled mode, the EA would skip this alignment and this
        engine would not."""
        if self.settings.gap_control != "op_stop":
            return
        if not self.pending_stops:            # orders_count.stop() > 0
            return
        if self._last_order_stop_count == len(self.pending_stops):
            return                            # the latch: nothing filled since
        if not self.orders or self.orders[-1].lvl < self.pending_stops[-1].lvl:
            return                            # get_max(...).is_order()
        if not self._align_pending_stops(time):
            return
        self._last_order_stop_count = len(self.pending_stops)
        # :232-233 - the EA recomputes the ORDINARY take-profit here (which is
        # what clears any no-loss override) and resets the ct timer.
        self._ct_override_active = False
        self._set_ct_reset(time)

    def _idle_align_due(self) -> bool:
        """PURE. True when _maybe_align_on_idle WOULD align on the next idle tick:
        the four early-return tests of that method, line for line (T-523, R1).

        WHY IT EXISTS. The reference calls _maybe_align_on_idle on EVERY idle tick
        of the pending-mode step, so the alignment lands on the first idle tick
        after the fill that made the deepest member of the layer a filled order.
        The fast walks (the single-side event walk and the interleaved driver,
        which asks the same _pending_skip_candidate) skip provably inert ticks,
        and "idle alignment due" was not among the things that make a tick
        non-inert: the rungs stayed where the fill left them, the latch stayed
        behind, the ct timer was not re-anchored (_set_ct_reset), and a later
        fill happened at another price and time - the cloud review's R1, found
        on 4 of 40 random tapes, max realized difference 9.78, pre-existing and
        independent of the risk-off lever. _pending_skip_candidate asks this
        predicate and visits the tick while it holds; the visit aligns (the
        method always succeeds in this port, see _align_pending_stops) and the
        latch ends the state, so the visits stop after one idle tick.

        A COPY, kept next to the method it mirrors on purpose: _maybe_align_on_idle
        itself is NOT routed through it, because that method runs on every idle
        tick of every reference run and a call on that path is a cost the OFF
        runs would pay (the T-514 per-tick-cost rule). The two cannot drift
        unnoticed: tests/test_t523_core_review.py asserts the predicate against
        the method on every state of the T-085 fill scene."""
        if self.settings.gap_control != "op_stop":
            return False
        if not self.pending_stops:
            return False
        if self._last_order_stop_count == len(self.pending_stops):
            return False
        return bool(self.orders) and self.orders[-1].lvl >= self.pending_stops[-1].lvl

    def _apply_far_pending_delete(self, tp: float) -> None:
        """FarPendingOrdersDelete (v1.52+, TLAP T12) - PROSE-DERIVED, see
        EngineSettings.far_pending_orders_delete's own comment for the
        source-availability caveat. A "far" rung = beyond the TP line
        (the doc defines a far pending as one carrying an individual
        stop, which is exactly the beyond_tp_line/fuse-bracket set in
        the v1.43 semantics this engine ports):
        - delete_all_always: drop EVERY beyond-TP rung at this TP recalc
          (the doc: after a knee opens and the bot recalcs TP, more than
          one can be deleted at once). Newly-beyond rungs created by the
          basket change this deletion itself causes are picked up on the
          NEXT refresh, not iterated to a fixpoint here - the real EA
          re-checks per tick/TP-control cycle too, and the doc gives no
          fixpoint semantics to port.
        - delete_far/near_on_max_open_orders: only when the grid is fully
          wound (all_order_count == MaxOpenOrders - the doc counts both
          opened and placed orders), delete exactly ONE beyond-TP rung:
          _far - the one nearest knee 1 (lowest lvl), _near - the one
          nearest the TP line (highest lvl of the beyond set; pendings'
          price is monotonic in lvl, and the beyond side is always the
          low-lvl end, so min/max lvl are the two doc-named picks).
        Deleting a rung changes the basket (pendings count in wavg/TP
        and in the order counter - _basket_entries/_all_order_count), so
        _basket_ver is bumped; that IS the mechanism by which _far/_near
        "free a slot for the deepest knee to reopen" per the doc."""
        mode = self.settings.far_pending_orders_delete
        if self.is_buy:
            beyond = [p for p in self.pending_stops if p.price >= tp]
        else:
            beyond = [p for p in self.pending_stops if p.price <= tp]
        if not beyond:
            return
        if mode == "delete_all_always":
            doomed = set(map(id, beyond))
        elif self._all_order_count() >= self.settings.max_open_orders:
            pick = min(beyond, key=lambda p: p.lvl) \
                if mode == "delete_far_on_max_open_orders" else max(beyond, key=lambda p: p.lvl)
            doomed = {id(pick)}
        else:
            return
        self.pending_stops = [p for p in self.pending_stops if id(p) not in doomed]
        self._basket_ver += 1
        self._costs_ver += 1

    def _refresh_pending_brackets(self, tp: float, spread_pts: float) -> None:
        """calc_take_profit::get_set_tp_if for the pending rows: rungs
        BEFORE the basket-TP line carry the basket TP itself; rungs BEYOND
        it get the tight "fuse" TP/SL at +-min_distance (+1 pip - the
        unconditional bit_multiplier addend the EA ships) around their own
        price, so a fill past the line closes itself immediately.

        FarPendingOrdersDelete (v1.52+) runs FIRST when enabled - a rung
        the active mode deletes never gets a bracket at all; whatever
        survives keeps the exact v1.43 bracket semantics below."""
        if not self.pending_stops:
            return
        if self.settings.far_pending_orders_delete != "delete_none":
            self._apply_far_pending_delete(tp)
            if not self.pending_stops:
                return
        min_dist = None
        for p in self.pending_stops:
            before = (p.price < tp) if self.is_buy else (tp < p.price)
            if before:
                p.tp, p.sl, p.beyond_tp_line = tp, None, False
                continue
            if min_dist is None:
                # + to_points(bit_multiplier()) - the EA's unconditional
                # 1-pip addend, as int points * Point() (calc_take_profit.mqh:172)
                min_dist = self._min_distance_from_market(spread_pts) + self._pips_to_price(1)
            if self.is_buy:
                p.tp = self._correct_price(p.price + min_dist)
                p.sl = self._correct_price(p.price - min_dist)
            else:
                p.tp = self._correct_price(p.price - min_dist)
                p.sl = self._correct_price(p.price + min_dist)
            p.beyond_tp_line = True

    def _process_fuse_closes(self, time, close_side_price: float) -> bool:
        """Terminal-side: an order carrying a fuse bracket closes on its own
        at its bracket price the moment the close side touches it -
        independently of the basket TP. Its realized profit stays with the
        cycle (folded in at cycle close)."""
        if self._trade_session_closed(time):
            # T82: a fuse bracket is a live order at the venue - it cannot
            # execute while the symbol's trade session is closed. Deferred,
            # not cancelled: the touch is re-evaluated on every later tick,
            # so it closes at the first in-session price that still hits.
            # INFERRED, NOT LOG-VERIFIED (see ENGINE_PARITY §5): no saved
            # agent log contains a bracket touch inside a break.
            self._deny("fuse_market_closed")
            return False
        changed = False
        for o in list(self.orders):
            if o.fuse_tp is None:
                continue
            if self.is_buy:
                hit_tp = close_side_price >= o.fuse_tp
                hit_sl = o.fuse_sl is not None and close_side_price <= o.fuse_sl
            else:
                hit_tp = close_side_price <= o.fuse_tp
                hit_sl = o.fuse_sl is not None and close_side_price >= o.fuse_sl
            if not (hit_tp or hit_sl):
                continue
            px = o.fuse_tp if hit_tp else o.fuse_sl
            profit = ((px - o.open_price) if self.is_buy else (o.open_price - px)) \
                * self.contract_size * o.lot
            if self.swap_settings is not None or self.commission_settings is not None:
                profit += order_cost_usd(
                    o.open_time, time, o.open_price, px, o.lot, self.is_buy,
                    self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                    open_contract_size=self._entry_contract_size(o), swap_rate_at=self._swap_rate_at,
                    round_to_cents=self.settings.round_costs_to_cents,
                )
            self._fuse_realized += profit
            self._note_fuse_deal(time, px, (o,))   # T-465, None-wired: no-op
            self.realized_total += profit  # realizes to the account NOW (task #7 balance)
            self._fuse_closed_count += 1
            self.orders.remove(o)
            changed = True
        if changed:
            self._basket_ver += 1
            self._costs_ver += 1
            self._fuse_alive = self._has_fuse_orders()
        return changed

    def _close_remnant_cycle(self, time, reason: str | None = "fuse") -> None:
        """is_need_close_orders()'s "no market orders left but pendings
        remain" branch: the side shuts down - pendings are deleted and the
        cycle closes with whatever the fuse orders realized."""
        self._basket_ver += 1
        self._costs_ver += 1
        open_time = self._cycle_open_time
        lifetime_hours = float((time - open_time) / np.timedelta64(1, "h")) if open_time is not None else 0.0
        self.cycles.append(GridCycleResult(
            direction=1 if self.is_buy else -1,
            levels=self._fuse_closed_count,
            open_time=open_time,
            close_time=time,
            lifetime_hours=lifetime_hours,
            profit=self._fuse_realized,
            closed=True,
            close_reason=reason,
            # T-465: every chunk already valued at its own deal (None unless a
            # deal rate is wired, or when the chunks are unknown)
            profit_deal=(self._fuse_realized_deal if self._deal_rate_at is not None else None),
        ))
        self.pending_stops = []
        self._pending_ladder_retry = None
        self._fuse_realized = 0.0
        self._fuse_realized_deal = 0.0
        self._fuse_closed_count = 0
        self._cycle_base_lot = None
        self._last_close_time = time

    def _pending_mode_step(self, times, bids, asks, spread_points, bar_range_pips, i: int, n: int) -> int:
        """One tick of the shared pending-mode loop - BOTH engines route
        through this whenever a pending or fuse-bracketed order is live, so
        the vectorized and reference engines cannot diverge on ladder
        mechanics. Terminal acts first (stop fills, fuse closes, TP), then
        the EA layer (alignment happened inside the fill handler, add/gap
        logic, ct timer). Returns the next tick index."""
        time = times[i]
        bid = bids[i]
        ask = asks[i]
        spread_pts = spread_points[i]
        close_side_price = bid if self.is_buy else ask
        open_side_price = ask if self.is_buy else bid

        self._record_floating_tick(i, time, self._floating_pnl(close_side_price))

        filled = self._process_pending_fills(time, open_side_price)
        fuse_closed = self._process_fuse_closes(time, close_side_price)
        if filled or fuse_closed:
            self._record_margin(time)

        if not self.orders:
            self._close_remnant_cycle(time)
            self._record_margin(time)
            return i + 1

        # Т80: a rung fill may have taken the basket to knee k on this very
        # tick - decide that BEFORE the TP/add logic, or the basket would
        # spend a tick deeper than the rule allows.
        if self._maybe_close_by_depth(time, close_side_price):
            return i + 1

        self._update_decay(time)                             # T-134
        self._update_age_tier(time)                          # T-613 stage A
        self._update_tp_swap(time)                           # T-415
        # T-151: the money close is decided BEFORE the TP logic, once per
        # tick, on the tick's own close-side price - same slot in both step
        # loops so slow==fast reduces to the shared trigger function.
        if self._maybe_close_by_money(time, close_side_price):
            return i + 1
        # T-351: the partial exit sits BETWEEN the money close and the take,
        # in BOTH step loops (tick_core has two - the 18.08 trap). After the
        # money close, because closing the whole basket dominates closing
        # part of it; before the take, because the drain moves the weighted
        # average and the take of THIS tick has to be the post-exit one.
        self._maybe_partial_exit(time, close_side_price)
        tp, hit_tp = self._tp_and_hit(close_side_price)
        if filled or fuse_closed or self.pending_stops:
            self._refresh_pending_brackets(tp, spread_pts)

        if hit_tp and self._trade_session_closed(time):
            # T82: same venue rejection as the plain path - see _step_tick
            self._deny("tp_market_closed")
            hit_tp = False

        if hit_tp:
            fill_idx = self.delay_model.advance(times, i)
            fill_price = bids[fill_idx] if self.is_buy else asks[fill_idx]
            self.cycles.append(self._close_all(
                times[fill_idx], fill_price,
                reason="ct_noloss" if self._ct_override_active else "tp"))
            self._record_margin(times[fill_idx])
            if self._suppress_reopen_once:
                # the "Invalid stops" manual-close fallback (_tp_and_hit) -
                # close_all_lvls() returns without reopening; knee 1 opens
                # on the NEXT tick's ordinary "no orders" flow instead
                self._suppress_reopen_once = False
            elif self._reopen_after_tp_close(fill_idx, times, bids, asks, spread_points, bar_range_pips):
                self._record_margin(times[fill_idx])
            return fill_idx + 1

        # T-362: возраст проверяется ПОСЛЕ тейка - цель на этом же тике
        # приоритетнее, а дедлайн уже прошёл и никуда не денется.
        if self._maybe_close_by_age(time, close_side_price):
            return i + 1

        # T-514: the risk-off FLATTEN (mode F) sits right behind the age close,
        # also AFTER the take, in BOTH step loops: a basket that can close on
        # its target on a risk-off tick closes on it - giving the profit up to
        # run the reaction would be a loss the rule never asked for - and the
        # state predicate does not go anywhere, it fires on the next tick. The
        # master test is inline: this is the per-tick reference loop, and a call
        # that is certain to return False is what a lever that is OFF costs.
        if self.settings.riskoff_book_lots > 0.0 and self._maybe_riskoff_flatten(
                time, close_side_price):
            return i + 1

        if self._service_pending_ladder_retry(time, open_side_price, close_side_price, spread_pts):
            if _ADDGATE_TRACE_PATH and _addgate_on(time):
                # this tick never reaches the add block at all - the one way
                # the pending path can silently skip the gate
                self._addgate_trace(time, "retry", orders=self._all_order_count())
            self._record_margin(time)
            return i + 1

        added = False
        if self._all_order_count() < self.settings.max_open_orders:
            last_price = self._deepest_price()
            step = self._pips_to_price(tiers.grid_step_pips(self.settings, self._next_level()))
            distance = (last_price - open_side_price) if self.is_buy else (open_side_price - last_price)
            if _ADDGATE_TRACE_PATH:
                self._last_deny = None
            if distance >= self._add_step(step) and self._can_add_level(time, spread_pts, bar_range_pips[i]):
                fill_idx = self.delay_model.advance(times, i)
                fill_open_side = asks[fill_idx] if self.is_buy else bids[fill_idx]
                self._resolve_add_trigger(times[fill_idx], fill_open_side, spread_points[fill_idx])
                self._settle_after_mutation(bids[fill_idx] if self.is_buy else asks[fill_idx])
                self._record_margin(times[fill_idx])
                tp_now = self._tp_price(bids[fill_idx] if self.is_buy else asks[fill_idx])
                self._refresh_pending_brackets(tp_now, spread_points[fill_idx])
                added = True
                i = fill_idx
            if _ADDGATE_TRACE_PATH and _addgate_on(time):
                self._addgate_trace(
                    time, "eval", orders=self._all_order_count(),
                    anchor=f"{last_price:.5f}", price=f"{open_side_price:.5f}",
                    dist=f"{distance / self.pip_size:.1f}",
                    step=f"{step / self.pip_size:.1f}",
                    trig=int(distance >= self._add_step(step)),
                    verdict="added" if added else (self._last_deny or "no_distance"))
        elif _ADDGATE_TRACE_PATH and _addgate_on(time):
            self._addgate_trace(time, "max_orders", orders=self._all_order_count())

        if added and self._maybe_close_by_depth(
                times[i], bids[i] if self.is_buy else asks[i]):
            return i + 1

        if not (added or filled or fuse_closed):
            if not self._maybe_apply_ct_timer(time):
                # the EA's THIRD branch (T-085). This is the PENDING-MODE
                # step, and it is the one that matters for the second
                # alignment: it is the loop that runs precisely while a gap
                # ladder is alive, which is the only situation where there is
                # anything to align. _step_tick carries the same two lines for
                # the ordinary path.
                self._maybe_align_on_idle(time)

        return i + 1

    def run(self, ticks: pd.DataFrame, resume: bool = False) -> list[GridCycleResult]:
        """ticks: DataFrame with time/bid/ask columns, sorted ascending by
        time. Apply fills.pad_spread() beforehand if spread padding is
        wanted - this method does not pad on its own.

        resume=True (T-221, 07.09.2026): this call CONTINUES an engine that
        was seeded from a previous run's boundary (engine/basket_state.py's
        apply_side_state, or engine/checkpoint.py's load_checkpoint) instead
        of modelling a fresh EA attach. See _prepare_run for the two things
        it changes. Default False is byte-identical to every pre-existing
        caller; adding the parameter is also what lifts checkpoint.py's
        load_checkpoint() refusal for this class - it checks for exactly
        this signature, and the two-part treatment its docstring demands is
        implemented in _prepare_run below.

        Uses raw numpy arrays instead of DataFrame.iloc[] for the per-tick
        loop - iloc access has real per-call overhead in pandas, and this
        loop can run over tens of millions of ticks for a multi-month
        window. This is precisely the kind of loop that must stay fast:
        the whole point of the Python engine is being faster than one MT5
        Tester pass per trial, not just tick-accurate."""
        self._prepare_run(ticks, resume=resume)
        n = self._rt_n
        i = 0
        while i < n:
            i = self._step_tick(i)
        return self._finish_run()

    def _spread_prep_key(self, pad_pips: float, force_max: bool) -> tuple:
        """Identity of the bid/ask pipeline a run's spread_points came from
        (T-223, 07.09.2026). Two sides may share ONE spread_points array only
        when these keys are equal - the pad/force pipeline is a PER-SIDE
        setting, so with different pads the padded tapes differ and so do the
        integer spreads derived from them.

        pad and force both off is the untouched-passthrough case
        (spread_prep.prepare_spread_arrays returns the inputs unchanged), so
        every such side reads the RAW tape and they all collapse to one key
        regardless of max_spread/pip_size/bit_mult - which is what keeps the
        pad-0 configs (the champions, and the determinism reference path)
        sharing exactly as they did before."""
        if pad_pips <= 0.0 and not force_max:
            return _SPREAD_PREP_RAW
        # only the inputs that actually reach _pad_force_chunk: pip_size
        # scales the pad, max_spread * bit_mult is the force ceiling.
        # point_size is compared separately by share_prepared_arrays (it
        # also divides the rint below).
        return (
            "pad",
            float(pad_pips),
            bool(force_max),
            float(self.settings.max_spread) if force_max else 0.0,
            float(self._bit_mult) if force_max else 0.0,
            float(self.pip_size) if pad_pips > 0.0 else 0.0,
        )

    def _prepare_run(self, ticks: pd.DataFrame, resume: bool = False) -> None:
        """Per-run array/cursor setup, split out of run() so an external
        driver (run_interleaved) can lockstep two engines tick by tick.

        resume=True (T-221): the caller seeded this engine from a previous
        run's boundary, so this is tick k+1 of one continuous life, not tick
        1 of a fresh attach. Two things change, both marked RESUME below:
        the run's first tick trades on the schedule row ALREADY REACHED
        (bridge_replay's native-defaults jump is a genuine attach moment and
        must not be re-modelled mid-life), and _rt_prev_time starts at the
        PREVIOUS run's last tick so the daily-close crossing over the
        boundary is seen exactly once, by this run."""
        times = ticks["time"].values
        bids = ticks["bid"].to_numpy()
        asks = ticks["ask"].to_numpy()
        n = len(ticks)

        # spread_pad_pips + force_max_spread (see EngineSettings): pipeline
        # moved to engine/spread_prep (2026-07-29, gold-night memory bomb) -
        # big mmap windows get ON-DISK padded arrays shared by every worker
        # instead of private per-process copies. Bit-identical expressions
        # (tests/test_spread_prep.py); pad+force off -> untouched passthrough.
        # real<=max -> widen to EXACTLY max around a fixed mid; real>max ->
        # untouched (the gate still fires). The vol-candle series below stays
        # on the ORIGINAL ticks (volatility is a market property, not
        # execution spread). Ceiling = the .set's own max_spread in the
        # gate's units (max_spread * bit_mult points).
        _pad = float(getattr(self.settings, "spread_pad_pips", 0.0) or 0.0)
        _force_max = getattr(self.settings, "force_max_spread", False) and self.settings.max_spread > 0
        if _pad > 0.0 or _force_max:
            from .spread_prep import prepare_spread_arrays
            bids, asks = prepare_spread_arrays(
                bids, asks, _pad, self.pip_size, _force_max,
                self.settings.max_spread, self._bit_mult, self.point_size)
        # T-223 (07.09.2026): remember WHICH pipeline produced this side's
        # spread_points, captured from the very locals just handed to
        # prepare_spread_arrays. share_prepared_arrays compares these keys
        # instead of re-deriving the pad from self.settings afterwards - by
        # then the schedule block below may already have replaced settings
        # with a row's, so a late re-read would answer about the wrong
        # object. See _spread_prep_key for what the tuple carries.
        spread_prep_key = self._spread_prep_key(_pad, _force_max)

        # ПЕРЕИСПОЛЬЗОВАНИЕ ПРОИЗВОДНЫХ МАССИВОВ (2026-07-10, бенчмарк
        # XAUUSD): движок может получить готовые spread_points /
        # bar_range_pips через атрибут _precomputed_derived (dict) - для
        # перебора многих конфигов над ОДНОЙ лентой (bench_xau_grid) их
        # пересчёт на каждый прогон стоил гигабайты транзиентов и секунды
        # CPU. ОТВЕТСТВЕННОСТЬ ВЫЗЫВАЮЩЕГО: массивы обязаны быть посчитаны
        # теми же функциями от ТОЙ ЖЕ ленты и тех же point/pip/vol-параметров
        # (бит-идентичность тривиальна - это те же значения).
        pre = getattr(self, "_precomputed_derived", None) or {}

        # SymbolInfoInteger(SYMBOL_SPREAD) is an INT point count - the raw
        # float division carries 19.999999-style noise that flips the EA's
        # integer spread <= MaxSpread comparisons on boundary ticks
        spread_points = pre.get("spread_points")
        if spread_points is None or _force_max or _pad > 0.0:
            # recompute from the (possibly padded/clamped) arrays - a precomputed
            # spread_points was derived from the raw tape, so a pad/force_max
            # must override it to reflect the widened spread
            spread_points = np.rint((asks - bids) / self.point_size)
        bar_range_pips = pre.get("bar_range_pips")
        if bar_range_pips is None:
            if self.settings.vol_candle_max_size != 0:
                # T-222: an ON-DISK .npy next to the tick sidecars, mmap-shared
                # by every worker on the box, instead of 8 bytes per tick of
                # PRIVATE memory in each of them for an identical array (see
                # engine/derived_prep.py; falls back to the in-RAM compute for
                # small/synthetic windows). READ-ONLY - every consumer of this
                # array only indexes it, same as the broadcast zeros below.
                bar_range_pips = shared_bar_range_pips(
                    ticks, self.settings.vol_candle_timeframe_minutes, self.pip_size,
                    point_size=self.point_size,
                )
            else:
                # zero-strided view, not n float64 zeros: on 100M+ tick
                # windows a materialized zeros() burned 1.5GB per engine
                # for a constant; reads are identical
                bar_range_pips = np.broadcast_to(np.float64(0.0), n)

        if self.schedule is not None:
            schedule_idx_per_tick = self.schedule.times.searchsorted(times, side="right") - 1
            # The EA applies schedule rows in post_tick_handler (api::process
            # -> bridge_replay::process) - AFTER the tick's trading logic. A
            # row with time T is therefore first TRADED one tick after the
            # first tick whose time >= T; the very first tick of a run always
            # trades on the input defaults (= base settings, index -1). Found
            # 2026-07-08 on dda15b8f: at the 09:00:00 hourly row switch the
            # real EA opened on the SECOND tick of the hour (1.09853), python
            # on the first (1.09857) - a 0.4-pip anchor shift that cascaded
            # through all 15 grid levels of the stuck cycle.
            # RESUME (T-221): the leading -1 IS bridge_replay's attach jump -
            # "the very first tick of a run always trades on the input
            # defaults". A continuation has no attach moment: its first tick
            # must trade on the row the previous run had already reached, i.e.
            # the row covering that run's LAST tick. _resume_sched_carry
            # carries that index (computed from the tape, uniformly for every
            # driver - see basket_state._schedule_carry).
            _head_idx = -1
            if resume:
                _carry = getattr(self, "_resume_sched_carry", None)
                if _carry:
                    _head_idx = int(_carry["next_row"]) - 1
            schedule_idx_per_tick = np.concatenate(([_head_idx], schedule_idx_per_tick[:-1]))
            # ScheduleCursor, NOT settings_at_index: rows the cursor jumps
            # over (all pre-pass rows on the first tick, any row no tick
            # lands on) are never applied - bridge_replay's own semantics
            #
            # LATENT BUG, not yet real (2026-07-14): this block runs
            # unconditionally on EVERY run() call, same as the fast engine's
            # equivalent setup in tick_core_fast.py used to - the one that
            # turned out to be wrong for a checkpoint-RESUMED call (see
            # engine/checkpoint.py's "resume" fix and its "NOT YET AN ACTIVE
            # BUG" note). Nothing currently checkpoints/resumes a
            # TickGridEngine (checkpoint.py's resume plumbing only reaches
            # VectorizedTickGridEngine via supervisor_worker.py; satellite
            # legs via run_portfolio/basket_builder.py never go through it),
            # so this is inert today - but if that ever changes, this needs
            # the SAME two-part fix: rebuild the cursor fresh (for the new
            # period's own final_stop_trading) while deriving settings from
            # the resumed row, not from index -1's native EA-attach
            # defaults.
            self._sched_cursor = self.schedule.make_cursor()
            if resume:
                # ...and the fresh cursor is placed where the previous run's
                # stood: this class applies ONLY the row it lands on, so
                # letting it jump to _head_idx would drop the accumulated
                # geometry whenever that row is a trending kill-switch (see
                # ScheduleCursor.seed).
                from .basket_state import seed_resume_cursor
                seed_resume_cursor(self, self._sched_cursor)
            current_schedule_idx = int(schedule_idx_per_tick[0])
            self.settings = self._sched_cursor.settings_for_index(current_schedule_idx)
        else:
            schedule_idx_per_tick = None
            current_schedule_idx = None

        # deferred set start: every tick strictly before start_time is a
        # no-op for this side (integer index compare in _step_tick - one
        # branch per tick, zero cost for the start_time=None default)
        self._rt_start_idx = int(times.searchsorted(self.start_time)) if self.start_time is not None else 0

        # int64-ВЬЮ времени (ноль копий: datetime64[ns] и есть свой ns-счёт)
        # для целочисленного ct-сравнения на no-action тиках - датовое
        # боксирование np-скаляра там стоило ~15% плотного прогона
        try:
            self._rt_times_ns = times.view("i8")
        except (TypeError, ValueError):
            self._rt_times_ns = times.astype("datetime64[ns]").view("i8")

        self._rt_times = times
        self._rt_bids = bids
        self._rt_asks = asks
        self._rt_n = n
        # T-221: the tape's last tick, the ONE timestamp a carry-over export
        # needs (basket_state._schedule_carry). Recorded by every path that
        # feeds an engine - the fast single-side run() keeps no _rt_times.
        self._last_tick_time = times[-1] if n else None
        self._rt_spread_points = spread_points
        self._rt_spread_prep_key = spread_prep_key
        self._rt_bar_range_pips = bar_range_pips
        self._rt_schedule_idx_per_tick = schedule_idx_per_tick
        self._rt_current_schedule_idx = current_schedule_idx
        # RESUME (T-221): the daily-close crossing (_step_tick's
        # should_force_close_daily) compares prev_time against this tick.
        # Seeded from times[0] a continuation would compare its first tick
        # against ITSELF and miss a crossing that falls in the gap between
        # the two runs' tapes; a continuous run compares it against the
        # previous tick, which is the previous run's last one.
        _resume_prev = getattr(self, "_resume_prev_time", None) if resume else None
        self._rt_prev_time = _resume_prev if _resume_prev is not None else (times[0] if n else None)

    def _step_tick(self, i: int) -> int:
        """Process tick i for this side, return the next tick index for this
        side (i+1 unless the delay model pushed a fill forward). Exactly the
        old run() loop body - run() and run_interleaved() both drive it."""
        if i < self._rt_start_idx:
            # deferred set start (PLAN_CORE §2): the EA isn't attached yet -
            # no trading, no gate/ct side effects, no curve points; the
            # schedule cursor jumps the skipped rows at the first live tick
            return i + 1
        times = self._rt_times
        bids = self._rt_bids
        asks = self._rt_asks
        n = self._rt_n
        spread_points = self._rt_spread_points
        bar_range_pips = self._rt_bar_range_pips
        schedule_idx_per_tick = self._rt_schedule_idx_per_tick

        if schedule_idx_per_tick is not None:
            new_idx = int(schedule_idx_per_tick[i])
            if new_idx != self._rt_current_schedule_idx:
                self._rt_current_schedule_idx = new_idx
                self.settings = self._sched_cursor.settings_for_index(new_idx)
                self._basket_ver += 1  # row change moves TP tiers

        if self._pending_machinery_live():
            i = self._pending_mode_step(times, bids, asks, spread_points, bar_range_pips, i, n)
            self._rt_prev_time = times[min(i, n) - 1]
            return i

        bid = bids[i]
        ask = asks[i]
        time = times[i]
        spread_pts = spread_points[i]
        vol_range = bar_range_pips[i]
        close_side_price_for_mark = bid if self.is_buy else ask
        if self._collect_float_curve:
            self.floating_pnl_curve.append(time, self._floating_pnl(close_side_price_for_mark))

        if self.orders and gating.should_force_close_daily(self.settings, self._rt_prev_time, time):
            if self._trade_session_closed(time):
                # T82: a daily forced close is still a market order and the
                # venue refuses it in the break. Return WITHOUT advancing
                # _rt_prev_time, so the crossing stays pending and fires on
                # the first in-session tick.
                self._deny("daily_market_closed")
                return i + 1
            # CloseAllOrders_EveryDay - forces the whole basket closed at
            # the current market price, regardless of TP.
            close_price = close_side_price_for_mark
            self.cycles.append(self._close_all(time, close_price, reason="daily"))
            self._record_margin(time)
            self._rt_prev_time = time
            return i + 1

        self._rt_prev_time = time

        if not self.orders:
            fill_price = ask if self.is_buy else bid
            if self._can_open_first_order(time, spread_pts, vol_range, fill_price):
                self._open_first_order(time, fill_price)
                self._record_margin(time)
            return i + 1

        close_side_price = bid if self.is_buy else ask
        self._update_decay(time)                             # T-134
        self._update_age_tier(time)                          # T-613 stage A
        self._update_tp_swap(time)                           # T-415
        # T-151: money close first - the same pre-TP slot as in
        # _pending_mode_step (the trap of 18.08: tick_core has TWO step loops)
        if self._maybe_close_by_money(time, close_side_price):
            return i + 1
        # T-351: same slot as in _pending_mode_step - after the money close,
        # before the take. See that call site for why both.
        self._maybe_partial_exit(time, close_side_price)
        _tp, hit_tp = self._tp_and_hit(close_side_price)

        if hit_tp and self._trade_session_closed(time):
            # T82 (2026-08-13). Closing is not gated by the EA - but it IS
            # gated by the VENUE. OrderClose inside the symbol's trade break
            # fails with [Market closed] and the EA retries on every tick
            # until the session opens: 7 827 failed CLOSES against 214
            # failed opens on one calm XAUUSD quarter, Monday-heavy (the
            # weekend gap arms TPs at 01:00 while trading opens at 01:05).
            # Modeled as "the cross is not a trigger this tick": the EA's
            # tick handler carries on to the add block and the ct timer
            # exactly as on any no-action tick, and the close lands on the
            # first in-session tick at ITS market price - the same
            # first-available-price convention as the normal branch below.
            # NOT a bare `return`: that would skip the ct deadline the fast
            # engine still fires, and slow==fast would part on the tick.
            self._deny("tp_market_closed")
            hit_tp = False

        if hit_tp:
            # Closing isn't gated by is_can_open_order() in the real EA -
            # only opens/adds are, so the spread/vol/schedule gates don't
            # apply here. The fill is at the crossing tick's MARKET price:
            # real quantized ticks essentially never touch a TP exactly,
            # so the tester executes at the first available price past the
            # level - confirmed 2026-07-08 by the Monday-gap cycles (real
            # +112 pips of gap overshoot vs a clamped-to-TP +35) after a
            # brief detour through "fill exactly at TP" made every config
            # python-pessimistic.
            fill_idx = self.delay_model.advance(times, i)
            fill_price = bids[fill_idx] if self.is_buy else asks[fill_idx]
            self.cycles.append(self._close_all(
                times[fill_idx], fill_price,
                reason="ct_noloss" if self._ct_override_active else "tp"))
            self._record_margin(times[fill_idx])
            if self._suppress_reopen_once:
                # the "Invalid stops" manual-close fallback (_tp_and_hit) -
                # close_all_lvls() returns without reopening; knee 1 opens
                # on the NEXT tick's ordinary "no orders" flow instead
                self._suppress_reopen_once = False
            elif self._reopen_after_tp_close(fill_idx, times, bids, asks, spread_points, bar_range_pips):
                self._record_margin(times[fill_idx])
            return fill_idx + 1

        # T-362: возраст проверяется ПОСЛЕ тейка, как и в первом цикле шага
        if self._maybe_close_by_age(time, close_side_price):
            return i + 1

        # T-514: the risk-off FLATTEN, behind the age close and the take - same
        # slot as in _pending_mode_step, see the call there for why.
        if self.settings.riskoff_book_lots > 0.0 and self._maybe_riskoff_flatten(
                time, close_side_price):
            return i + 1

        added = False
        if len(self.orders) < self.settings.max_open_orders:
            open_side_price = ask if self.is_buy else bid
            # T-351: both are identities while the partial exit is off. With
            # it on they hold the ladder at its high-water rung, so a drain
            # does not hand the next add a shallower anchor and a re-used
            # level number - see _partial_exit_anchor for the cost pump that
            # would otherwise be.
            last_price = self._partial_exit_anchor(self.orders[-1].open_price)
            step = self._pips_to_price(tiers.grid_step_pips(
                self.settings, self._partial_exit_level(len(self.orders) + 1)))
            distance = (last_price - open_side_price) if self.is_buy else (open_side_price - last_price)
            if _ADDGATE_TRACE_PATH:
                self._last_deny = None

            if distance >= self._add_step(step) and self._can_add_level(time, spread_pts, vol_range):
                # ONE order per tick at the fill tick's MARKET price
                # (the EA's open_lvl_handler semantics - the old engine
                # opened whole theoretical-price chains in one tick);
                # a genuine is_gap() inside resolves into the pending
                # ladder instead.
                fill_idx = self.delay_model.advance(times, i)
                fill_open_side = asks[fill_idx] if self.is_buy else bids[fill_idx]
                self._resolve_add_trigger(times[fill_idx], fill_open_side, spread_points[fill_idx])
                self._settle_after_mutation(bids[fill_idx] if self.is_buy else asks[fill_idx])
                if self.pending_stops:
                    tp_now = self._tp_price(bids[fill_idx] if self.is_buy else asks[fill_idx])
                    self._refresh_pending_brackets(tp_now, spread_points[fill_idx])
                self._record_margin(times[fill_idx])
                i = fill_idx
                added = True
            if _ADDGATE_TRACE_PATH and _addgate_on(time):
                self._addgate_trace(
                    time, "eval", orders=len(self.orders),
                    anchor=f"{last_price:.5f}", price=f"{open_side_price:.5f}",
                    dist=f"{distance / self.pip_size:.1f}",
                    step=f"{step / self.pip_size:.1f}",
                    trig=int(distance >= self._add_step(step)),
                    verdict="added" if added else (self._last_deny or "no_distance"))
        elif _ADDGATE_TRACE_PATH and _addgate_on(time):
            self._addgate_trace(time, "max_orders", orders=len(self.orders))

        if added and self._maybe_close_by_depth(
                times[i], bids[i] if self.is_buy else asks[i]):
            return i + 1

        if not added:
            # Reached whenever neither a TP-close nor a level-add
            # happened this tick (whether because price didn't trigger
            # anything, or a gate blocked an otherwise-triggered add) -
            # mirrors is_ct_elapsed() being the "else" branch of
            # is_can_open_order() in the real EA. i is unchanged on this
            # branch (only the added-branch advances it), so the ns-view
            # lookup matches `time` exactly.
            if not self._maybe_apply_ct_timer(time, self._rt_times_ns[i]):
                # the EA's THIRD branch: neither an add nor a ct fire, i.e.
                # logic_handler.mqh's final `else` (T-085)
                self._maybe_align_on_idle(time)

        return i + 1

    def _finish_run(self) -> list[GridCycleResult]:
        if _GATE_STATS_PATH:
            with open(_GATE_STATS_PATH, "a", encoding="utf-8") as _gfh:
                _gfh.write(f"{'BUY ' if self.is_buy else 'SELL'} "
                           f"spread_trips={self._gate_trips.get('spread', 0)} "
                           f"spread_calls={self._gate_trips.get('spread_calls', 0)} "
                           f"spread_max_seen={self._gate_trips.get('spread_max_seen', 0)} "
                           f"vol_trips={self._gate_trips.get('vol', 0)}\n")
                for _t, _sp in self._gate_arm_times:
                    _gfh.write(f"ARM {'BUY ' if self.is_buy else 'SELL'} {_t} {_sp}\n")
        times = self._rt_times
        bids = self._rt_bids
        asks = self._rt_asks
        n = self._rt_n
        still_open = self._open_cycle_snapshot(
            times[-1] if n else None,
            ((bids[-1] if self.is_buy else asks[-1]) if n else None),
        )
        if still_open is not None:
            self.cycles.append(still_open)
        elif (n and not self.orders and (self.pending_stops
                                         or self._fuse_closed_count > 0
                                         or self._fuse_realized != 0.0)
              # T-221: NOT at a carry-over boundary. This branch models the
              # end of the ACCOUNT'S life ("tape ended mid-fuse"); it deletes
              # the pendings and books the fuse remnant as an end_of_test
              # close. At a fold boundary the account does not end - the
              # ladder is exactly what the next fold must inherit - so a run
              # whose caller is about to export its state skips it. The flag
              # is read with getattr so an old pickled checkpoint (which has
              # no such attribute) unpickles unchanged.
              and not getattr(self, "_carry_over_boundary", False)):
            # tape ended mid-fuse (orders realized, pendings still armed):
            # without this the cycle record vanished together with its
            # realized remnant - same loss class as the stop-out sweep
            # (see _stop_out_check, 2026-07-11)
            self._close_remnant_cycle(times[-1], reason="end_of_test")

        return self.cycles


def _spread_prep_key_of(engine: "TickGridEngine") -> tuple:
    """The key _prepare_run recorded for this engine's spread_points (T-223).

    An engine whose arrays were published by something other than
    _prepare_run (live/feed.py's LiveFeed writes _rt_spread_points directly)
    carries no key: it gets a unique one, so sharing is simply refused rather
    than guessed at - the feed already hands both sides the same array by
    construction and does not need this function's help."""
    key = getattr(engine, "_rt_spread_prep_key", None)
    return key if key is not None else ("unprepared", id(engine))


def share_prepared_arrays(short_engine: "TickGridEngine", long_engine: "TickGridEngine") -> None:
    """Drop duplicate per-tick derived arrays between the two engines of an
    interleaved pair (2026-07-10, бенчмарк XAUUSD на 186М тиков): both sides
    prepare over the SAME ticks, so spread_points (= f(ticks, point_size))
    and bar_range_pips (= f(ticks, vol-параметры, pip_size)) are
    bit-identical whenever the parameters match - keep one copy. Every
    consumer only READS these arrays. Call strictly after both engines'
    _prepare_run; ~3GB per pair saved on 100M+ tick windows.

    T-223 (07.09.2026): spread_points is f(ticks, point_size) ONLY while the
    spread pad/force pipeline is off. spread_pad_pips and force_max_spread
    are PER-SIDE settings, and _prepare_run recomputes spread_points from the
    PADDED arrays whenever either is set - so equal point_size alone was not
    enough, and a pair with different pads had the long side silently trading
    the short side's spread (the gate reads spread_points, and so does every
    _resolve_add_trigger / _refresh_pending_brackets call). The keys compared
    here are recorded inside _prepare_run from the values actually used; when
    they differ each side simply keeps its own array."""
    if (short_engine.point_size == long_engine.point_size
            and _spread_prep_key_of(short_engine) == _spread_prep_key_of(long_engine)):
        long_engine._rt_spread_points = short_engine._rt_spread_points
    s, l = short_engine.settings, long_engine.settings
    if (short_engine.pip_size == long_engine.pip_size
            and s.vol_candle_max_size == l.vol_candle_max_size
            and s.vol_candle_timeframe_minutes == l.vol_candle_timeframe_minutes):
        long_engine._rt_bar_range_pips = short_engine._rt_bar_range_pips


def make_single_side_free_margin(deposit: float):
    """A free_margin_fn for a SEQUENTIAL or FAST (single-side) engine -
    the per-side approximation of the EA's free_check margin gate this
    project's own planning already anticipated but never wired in (see
    ENGINE_PARITY.md §3/8.1, PARITY_SPECS.md's retired
    "enable_free_margin_check" note): `equity_side - margin_side -
    margin_new < 0` -> refuse. No cross-side hedging discount (unlike
    _make_interleaved_account's exact _free_margin - a single-side run has
    no other side's positions to hedge against, so its own open orders'
    margin is simply lot*price*contract_size/leverage, unreduced).

    `price` is used for BOTH the new order's margin AND marking this
    side's existing open orders' floating P&L - the same single-price
    simplification the EA's own bid/ask spread makes negligible at grid
    scale, and exactly the approximation PARITY_SPECS.md's original design
    already accepted for this flag.

    deposit is a plain closed-over constant, not re-derived from anything
    the engine tracks - the caller's OWN reference_deposit (e.g.
    supervisor_worker.run_one_trial's), so an "infinite balance" pass
    (deposit >= ~500k, see catalog/standard_format.py's
    INFINITE_BALANCE_THRESHOLD) naturally almost never trips this gate by
    construction - no special-casing needed, a huge deposit genuinely
    never runs out of free margin at realistic grid depths."""
    def _free_margin(engine, time, price: float, lot: float) -> float:
        balance = deposit + engine.realized_total + engine._accrued_open_costs(time)
        floating = engine._floating_pnl(price)
        used_margin = (sum(o.lot * o.open_price for o in engine.orders)
                       * engine.contract_size / engine.account_leverage)
        new_margin = lot * price * engine.contract_size / engine.account_leverage
        return balance + floating - used_margin - new_margin
    return _free_margin


# tick_prelude() outcomes - what the account-level block decided for this
# tick (see _make_interleaved_account): the EA's tick_handler either falls
# through to the side handlers, returns early after a close-all guard, or
# the tester terminates the pass on a stop-out.
_PRELUDE_STEP = 0
_PRELUDE_SKIP = 1
_PRELUDE_STOP = 2


class _InterleavedAccount:
    """The account-scoped state of an interleaved run, built by
    _make_interleaved_account(). One instance is shared by whichever driver
    walks the ticks - run_interleaved (per-tick lockstep) or the event-driven
    fast driver - so the guard/stop-out/копилка semantics live in exactly one
    place and the two drivers cannot drift apart."""

    __slots__ = (
        "tick_prelude", "finish", "guards", "balance", "account_equity",
        "hedged_used_margin", "latch_state", "bite_last", "time_keys",
        "stop_out_level_percent", "ledger_sweep", "sweep",
    )


def _in_run_sweep(ledger_sweep) -> bool:
    """T-600 E4 (18.10.2026): the in-run копилка switch of the interleaved account as a BOOLEAN, taken by run_interleaved and run_interleaved_fast (NOT inside _make_interleaved_account: LiveAccount
    mirrors that factory verbatim under a source-hash guard, and the live driver passes the literal False). The callers hand over the money-handling MODE as it came (run_fixed_pass -> run_one_trial ->
    run_interleaved_fast): the string "none" of every history run (scripts/t485_reserve.py) is TRUTHY, so those runs swept inside the account - the running balance lost every win while the
    lots, the margin gate and the guards read it - and the string "withdraw" (judged afterwards by ledger.run_withdrawal on the finished curves, never in the run) did the same. Only True and
    the mode "sweep" sweep in the run (a plain 0 or 1 keeps its old meaning); False, None, "none" and "withdraw" leave the running balance plain; any other value is refused by stop_out._ledger_mode, as it is everywhere else."""
    if ledger_sweep is None or isinstance(ledger_sweep, (int, np.integer, np.bool_)):             # a bool, a numpy bool or an old 0/1 keeps its truthiness
        return bool(ledger_sweep)
    from .stop_out import _ledger_mode
    return _ledger_mode(ledger_sweep) == "sweep"


def _make_interleaved_account(
    short_engine: TickGridEngine,
    long_engine: TickGridEngine,
    ticks: pd.DataFrame,
    account_guards: AccountGuards | None,
    deposit: float,
    stop_out_level_percent: float | None,
    ledger_sweep: bool,
) -> _InterleavedAccount:
    """Validates the engine pair, wires the cross-side account closures onto
    both engines (_account_funds_fn / _free_margin_fn), and returns the
    account object whose tick_prelude(i) is the EA's account-level
    tick_handler block (entry_point.mqh:283-361) plus the tester's minute
    stop-out check and the копилка sweep - everything a driver must run for
    tick i BEFORE the side handlers. MUST be called after both engines'
    _prepare_run (it reads the _rt_* arrays)."""
    if short_engine.is_buy or not long_engine.is_buy:
        raise ValueError("pass (short_engine, long_engine) in that order")
    for eng in (short_engine, long_engine):
        if eng.delay_model.min_ms != 0 or eng.delay_model.max_ms != 0:
            raise ValueError("run_interleaved requires ExecutionDelayModel(min_ms=0, max_ms=0) on both engines")
    if short_engine._gates is not long_engine._gates:
        raise ValueError("both engines must share one GateTimers instance (shared_gates=...)")

    # Account funds supplier for balance-scaled base lots (task #8):
    # called lazily at knee-1 opens only. _cur_tick_idx tracks the tick the
    # equity variant marks floating at.
    _cur_tick_idx = [0]

    # КОПИЛКА (ledger_sweep, спека пользователя 2026-07-05 + «оба прогона»
    # 2026-07-09): любой ПОЛОЖИТЕЛЬНЫЙ прирост реализованного результата
    # немедленно выводится со счёта - активный баланс двигается только
    # вниз, выведенное недосягаемо для просадки и стоп-аута. При включении
    # балансовые лоты, маржин-гейт, аккаунт-гарды и стоп-аут видят
    # АКТИВНЫЙ баланс. В реальном тестере режим невоспроизводим (вывода
    # средств нет) - прогоны с копилкой не сверяются с MT5 напрямую.
    _withdrawn = [0.0]
    _swept_realized = [0.0]

    def _sweep_tick() -> None:
        r = short_engine.realized_total + long_engine.realized_total
        d = r - _swept_realized[0]
        if d > 0.0:
            _withdrawn[0] += d
        _swept_realized[0] = r

    def _balance() -> float:
        return (deposit + short_engine.realized_total + long_engine.realized_total
                - _withdrawn[0])

    def _account_funds(use_balance: bool) -> float:
        bal = _balance()
        if use_balance:
            return bal
        i = _cur_tick_idx[0]
        if _INRUN_CONV:
            t = short_engine._rt_times[i]
            return (bal
                    + long_engine._floating_pnl(short_engine._rt_bids[i])
                    * long_engine._conv_day_factor(t)
                    + short_engine._floating_pnl(short_engine._rt_asks[i])
                    * short_engine._conv_day_factor(t))
        return (bal
                + long_engine._floating_pnl(short_engine._rt_bids[i])
                + short_engine._floating_pnl(short_engine._rt_asks[i]))

    short_engine._account_funds_fn = _account_funds
    long_engine._account_funds_fn = _account_funds

    # EA margin gate (free_check port, 2026-07-09): the tester's
    # ACCOUNT_MARGIN_FREE minus the new order's margin, solved from 9047
    # EA probe lines of the XAUUSD day-1 agent log ($0.01 on every
    # unambiguous probe). Used margin follows MT5's hedged rule
    # (margin_hedged_use_leg=false): the uncovered volume of the larger
    # leg at ITS lot-weighted open price + the overlapped volume at the
    # weighted price of ALL positions, margined at SYMBOL_MARGIN_HEDGED
    # per lot. Position margin is fixed at the OPEN price; the new order
    # margins at the passed fill-side price.
    if short_engine.account_leverage != long_engine.account_leverage:
        raise ValueError("both engines must share one account_leverage")
    if short_engine.contract_size != long_engine.contract_size \
            or short_engine.margin_hedged != long_engine.margin_hedged:
        raise ValueError("both engines must share one symbol (contract_size/margin_hedged)")
    _lev = float(short_engine.account_leverage)
    _contract = short_engine.contract_size
    _mh = short_engine.margin_hedged

    def _hedged_used_margin() -> float:
        # formula lives in engine/hedged_margin.py - the SINGLE copy, shared
        # with the post-hoc stop-out detector, which used to contradict this
        # one and liquidated accounts MT5 never did (core #108)
        bl = blp = sl = slp = 0.0
        for o in long_engine.orders:
            bl += o.lot
            blp += o.lot * o.open_price
        for o in short_engine.orders:
            sl += o.lot
            slp += o.lot * o.open_price
        return float(hedged_used_margin(bl, blp, sl, slp, _contract, _mh, _lev))

    def _free_margin(_engine, _time, price: float, lot: float) -> float:
        # _time (2026-07-16, added when the single-side approximation was
        # wired in - see make_single_side_free_margin() below) is unused
        # here on purpose: this closure derives "now" from the driver-
        # synchronized _cur_tick_idx instead, exactly as before - a
        # cross-side interleaved run's own tick_prelude() is what advances
        # that index, and it's guaranteed in sync with the tick the caller
        # is really on, so re-deriving it from the passed time would be
        # redundant, not more correct.
        i = _cur_tick_idx[0]
        t = short_engine._rt_times[i]
        # accrued costs of the OPEN orders: the tester already посадил их
        # на баланс/позицию (входные комиссии при открытии, своп на
        # ролловерах), движок реализует их только при закрытии цикла
        bal = (_balance()
               + short_engine._accrued_open_costs(t) + long_engine._accrued_open_costs(t))
        if _INRUN_CONV:
            # UPDATE 39 experiment: mark every price-money term at the day's
            # rate. ONE symbol factor for the margin terms (the sides differ
            # only by the conversion pair's bid/ask spread), per-side factors
            # for floating - same conventions as the guard/stop-out marks.
            f_l = long_engine._conv_day_factor(t)
            f_s = short_engine._conv_day_factor(t)
            floating = (long_engine._floating_pnl(short_engine._rt_bids[i]) * f_l
                        + short_engine._floating_pnl(short_engine._rt_asks[i]) * f_s)
            return bal + floating - _hedged_used_margin() * f_l - lot * _contract * f_l * price / _lev
        floating = (long_engine._floating_pnl(short_engine._rt_bids[i])
                    + short_engine._floating_pnl(short_engine._rt_asks[i]))
        return bal + floating - _hedged_used_margin() - lot * _contract * price / _lev

    short_engine._free_margin_fn = _free_margin
    long_engine._free_margin_fn = _free_margin

    # Tester stop-out (2026-07-09, decoded from the XAUUSD 12:20:00 log):
    # the server evaluates the margin level ONLY on the FIRST TICK OF A
    # NEW MINUTE (proven: the 12:19 minute opened at 52.34% and the level
    # dove to 1.49% INSIDE the minute with no reaction; the 12:20 minute
    # opened at 12.50% - the exact figure the log prints). When
    # equity/margin*100 <= stop_out_level_percent there, it closes
    # positions by INDEX over the open-order list with the index STILL
    # incremented after each removal - so effectively every second
    # position goes, oldest first (710->712->714->716->718->734 in the
    # real pass, each next = list[i] of the shrunken list). If the level
    # never recovers by the end of that sweep the TEST TERMINATES: the
    # remaining positions are closed "due end of test" from the list's
    # tail (743->719->717->715->713->711), all at the same tick's price.
    # None (default) = no stop-out modeling, bit-identical to before.
    _stopped_out = [None]  # [time] once triggered

    def _account_equity(i) -> float:
        t = times_all[i]
        return (_balance()
                + short_engine._accrued_open_costs(t) + long_engine._accrued_open_costs(t)
                + long_engine._floating_pnl(bids_arr[i])
                + short_engine._floating_pnl(asks_arr[i]))

    _so_trace = os.environ.get("NEVOD_SO_TRACE") == "1"

    _min_margin_lvl = [None]  # Ядро-5: минимум по минутным чекам за прогон

    def _stop_out_check(i) -> bool:
        """True = счёт ликвидирован, прогон терминирован."""
        used = _hedged_used_margin()
        if used <= 0.0:
            return False
        _lvl = _account_equity(i) / used * 100.0
        if _min_margin_lvl[0] is None or _lvl < _min_margin_lvl[0]:
            _min_margin_lvl[0] = _lvl
        if _so_trace and _lvl < 90.0:
            print(f"[so-trace] {times_all[i]} level={_lvl:.2f}% used={used:.2f}", flush=True)
        if _lvl > stop_out_level_percent:
            return False
        t = times_all[i]
        bid, ask = bids_arr[i], asks_arr[i]
        combined = sorted(
            [(long_engine, o) for o in long_engine.orders]
            + [(short_engine, o) for o in short_engine.orders],
            key=lambda eo: eo[1].open_time.astype("int64"),
        )
        # Стоп-аут ТЕРМИНИРУЕТ ТЕСТ ВСЕГДА - оба реальных лога (XAUUSD_test
        # 12:20, xau6 15:46) закрывают всё в одну секунду: часть позиций
        # с маркировкой «stop out» (каждая вторая - индексный свип
        # сервера), остаток «end of test», и никакого продолжения - даже
        # когда уровень после свипа восстановился бы (xau6: после 9 из 18
        # уровень стал бы ~65-74%, но MT5 всё равно остановил тест).
        # Прежние модели («остановка свипа при восстановлении», затем
        # «проверка после полного свипа») давали системный перекос
        # «py умирает позже и глубже» (-11197/-10396 против -7500 у MT5;
        # so-trace 2026-07-10). Для итога маркировка не важна - всё
        # закрывается по рыночной цене того же тика в порядке свипа.
        idx = 0
        while idx < len(combined):
            eng, o = combined.pop(idx)
            eng._force_close_order(o, t, bid if eng.is_buy else ask, reason="stop_out")
            idx += 1
        for eng, o in reversed(combined):
            # остаток сервер маркирует «end of test» - та же секунда, та же
            # цена, различие только в метке (как в реальных логах)
            eng._force_close_order(o, t, bid if eng.is_buy else ask, reason="end_of_test")
        for eng in (long_engine, short_engine):
            # ликвидация отменяет и отложки: без этого сторона с живой
            # fuse-механикой (pending_stops взведены на глубокой сетке -
            # ровно состояние умирающего грида) НЕ закрывала remnant-цикл
            # в _force_close_order и ЗАПИСЬ цикла терялась вместе с его
            # −realized (Роботест-eurusd 2025: short −10854 в
            # realized_total, ноль следов в cycles; найдено 2026-07-11
            # экспериментом добавочных сеток). Деньги (realized_total,
            # баланс, леджер) были верны - терялась только карточная
            # статистика циклов.
            if not eng.orders and (eng.pending_stops or eng._fuse_closed_count > 0
                                   or eng._fuse_realized != 0.0):
                eng._close_remnant_cycle(t, reason="stop_out")
        _stopped_out[0] = t
        return True

    g = account_guards
    # StopTrade_ByDrawdown* hysteresis latches (file-scope in the EA)
    st_pct_latched = False
    st_money_latched = False
    bite_last = {}
    if g is not None:
        for eng in (short_engine, long_engine):
            eng._no1order_by_drawdown_percent = g.no1order_by_drawdown_percent
        # bite timers start armed-from-run-start (the EA creates them at
        # init; first bite waits a full interval from there) - "run start"
        # for a deferred-start side (start_time) is its first LIVE tick
        times_arr = short_engine._rt_times
        bite_last = {
            id(eng): times_arr[min(eng._rt_start_idx, len(times_arr) - 1)] if len(times_arr) else None
            for eng in (short_engine, long_engine)
        }

    bids_arr = short_engine._rt_bids
    asks_arr = short_engine._rt_asks
    times_all = short_engine._rt_times

    # Минутный/дневной КЛЮЧ, а не массив (T-222). До этого здесь строился
    # int64-массив длиной в ленту - 8 байт на тик ПРИВАТНО в каждом воркере
    # (плюс такой же `days` в fast-драйвере) ради чисел, которые уже лежат в
    # общей mmap-ленте. MinuteKeys отвечает на те же вопросы из int64-ВЬЮ
    # ленты (нулевая копия); перебор конфигов над одной лентой по-прежнему
    # может подать готовый mmap-сайдкар через
    # _precomputed_derived["minutes_i64"] - тогда читается он.
    pre = getattr(short_engine, "_precomputed_derived", None) or {}
    _minutes = MinuteKeys(short_engine._rt_times_ns, pre.get("minutes_i64"))
    _prev_minute = [-1]

    # StopTrade hysteresis (evaluated for the ladder of elifs in
    # tick_prelude, like the EA calls the functions in its else-if chain;
    # the latch state must update whenever the branch is REACHED, so it is
    # only evaluated inside that branch)
    def _stop_trade_active(dd_percent: float, dd_currency: float) -> bool:
        nonlocal st_pct_latched, st_money_latched
        pct_on = False
        if g.stop_trade_by_drawdown_percent > 0:
            if st_pct_latched:
                pct_on = dd_percent >= g.stop_trade_by_drawdown_percent_off
                if not pct_on:
                    st_pct_latched = False
            else:
                pct_on = dd_percent >= g.stop_trade_by_drawdown_percent
                if pct_on and g.stop_trade_by_drawdown_percent_off != 0:
                    st_pct_latched = True
        money_on = False
        if g.stop_trade_by_drawdown_money > 0:
            if st_money_latched:
                money_on = dd_currency >= g.stop_trade_by_drawdown_money_off
                if not money_on:
                    st_money_latched = False
            else:
                money_on = dd_currency >= g.stop_trade_by_drawdown_money
                if money_on and g.stop_trade_by_drawdown_money_off != 0:
                    st_money_latched = True
        return pct_on or money_on

    def tick_prelude(i: int) -> int:
        """The account-level block for tick i, in the EA's exact order:
        копилка sweep -> tester minute stop-out -> account guards. Returns
        _PRELUDE_STEP (fall through to the side handlers), _PRELUDE_SKIP (a
        close-all guard fired - the EA's tick_handler returns before the
        side handlers) or _PRELUDE_STOP (stop-out terminated the test)."""
        _cur_tick_idx[0] = i
        if ledger_sweep:
            _sweep_tick()
        if stop_out_level_percent is not None and _minutes.minute(i) != _prev_minute[0]:
            # сервер смотрит на уровень только на первом тике новой минуты
            _prev_minute[0] = _minutes.minute(i)
            if _stop_out_check(i):
                # терминация теста по стоп-ауту - как реальный тестер
                return _PRELUDE_STOP
        if g is not None:
            bid, ask = bids_arr[i], asks_arr[i]
            # close-side prices: buy marks at bid, sell at ask. profit_clear,
            # not pips-only: the EA guard drawdown is -profit_clear_currency()
            # = -(get_profit_in_currency + commission + swap) (order.mqh:99,
            # layer_account.mqh:61) - the OPEN positions' accrued swap +
            # commission are part of it (core #108 UPDATE 31/32; the fast
            # driver's _GuardWalk folds the same accrued into its affine const,
            # day-bounded for the swap step). _accrued_open_costs is cached per
            # (basket_ver, calendar day), so this is one lookup, not a re-sum.
            t_now = times_all[i]
            # price-floating scaled by the day's contemporaneous-over-static
            # conversion ratio (core #108 UPDATE 36) - the accrued term is NOT
            # scaled: its swap component is already priced through the same
            # rate_at closure inside order_cost_usd, and commission follows
            # the same static convention on every path (parity).
            fl_long = (long_engine._floating_pnl(bid) * long_engine._conv_day_factor(t_now)
                       + long_engine._accrued_open_costs(t_now))
            fl_short = (short_engine._floating_pnl(ask) * short_engine._conv_day_factor(t_now)
                        + short_engine._accrued_open_costs(t_now))
            floating = fl_long + fl_short
            balance = _balance()
            dd_currency = -floating                        # layer_account::drawdown_currency
            profit_percent = floating / (balance / 100.0)  # profit_clear_percent
            dd_percent = -profit_percent
            short_engine._account_dd_percent = dd_percent
            long_engine._account_dd_percent = dd_percent
            short_engine._block_work_by_stop_trade = False
            long_engine._block_work_by_stop_trade = False

            if _GUARD_TRACE_PATH and dd_currency > _guard_peak[0]:
                # running MAXIMUM of the guard's own drawdown measure: the EA
                # logs the value it fired on ("Убыток 1772.50 больше 1760.00
                # разрешенного значения"), so this says exactly how far python
                # got from that threshold and when - the question a guard-cliff
                # job (NZDCAD_s0) turns on.
                # U49 live-tick diagnostic extension (2026-07-26): the raw
                # components + the full order composition ride along as JSON,
                # so an offline pass can re-mark the SAME native quantity at
                # the exact per-tick conversion rate (the question CHFJPY_s5
                # turns on: is python's fire a mark-granularity artifact or a
                # real composition divergence).
                _guard_peak[0] = dd_currency
                import json as _json
                _rec = {
                    "t": str(t_now), "dd_money": round(dd_currency, 6),
                    "dd_pct": round(dd_percent, 4), "balance": round(balance, 2),
                    "fl_long": round(fl_long, 6), "fl_short": round(fl_short, 6),
                    "price_long_static": round(long_engine._floating_pnl(bid), 6),
                    "price_short_static": round(short_engine._floating_pnl(ask), 6),
                    "acc_long": round(long_engine._accrued_open_costs(t_now), 6),
                    "acc_short": round(short_engine._accrued_open_costs(t_now), 6),
                    "factor_long": long_engine._conv_day_factor(t_now),
                    "factor_short": short_engine._conv_day_factor(t_now),
                    "thr": g.close_all_by_drawdown_money,
                    "orders_long": [(float(o.open_price), float(o.lot)) for o in long_engine.orders],
                    "orders_short": [(float(o.open_price), float(o.lot)) for o in short_engine.orders],
                }
                with open(_GUARD_TRACE_PATH, "a", encoding="utf-8") as _gfh:
                    _gfh.write(_json.dumps(_rec) + "\n")

            close_by_profit = ((g.close_all_by_profit_percent > 0
                                and profit_percent >= g.close_all_by_profit_percent)
                               or (g.close_all_by_profit_money > 0
                                   and floating >= g.close_all_by_profit_money))
            close_by_dd = ((g.close_all_by_drawdown_percent > 0
                            and dd_percent >= g.close_all_by_drawdown_percent)
                           or (g.close_all_by_drawdown_money > 0
                               and dd_currency >= g.close_all_by_drawdown_money))

            if (close_by_profit or close_by_dd) \
                    and long_engine._trade_session_closed(times_all[i]):
                # T82: guard closes are market orders like any other - the
                # venue refuses them in the break. The condition is
                # re-evaluated every tick, so the guard fires on the first
                # in-session tick instead of at a price that was never
                # tradable. Both sides share one symbol, hence one check.
                long_engine._deny("guard_market_closed")
                short_engine._deny("guard_market_closed")
            elif close_by_profit or close_by_dd:
                # mark_close_all_orders on both sides: module close runs
                # within the same tick's handlers, then tick_handler
                # returns - no reopen this tick
                for eng, px in ((short_engine, ask), (long_engine, bid)):
                    if eng.orders:
                        eng.cycles.append(eng._close_all(times_all[i], px, reason="guard_close_all"))
                        eng._record_margin(times_all[i])
                    elif eng.pending_stops:
                        eng.pending_stops = []
                        eng._close_remnant_cycle(times_all[i], reason="guard_close_all")
                    if close_by_dd and g.close_all_by_drawdown_stop_trade:
                        eng._is_block_work = True
                return _PRELUDE_SKIP
            elif (g.bite_by_drawdown_percent > 0 and g.bite_interval_sec > 0
                    and dd_percent >= g.bite_by_drawdown_percent):
                worse = long_engine if fl_short > fl_long else short_engine
                elapsed = (times_all[i] - bite_last[id(worse)]) / np.timedelta64(1, "s")
                if worse.orders and elapsed >= g.bite_interval_sec:
                    px = bid if worse.is_buy else ask
                    if worse.bite_worst_order(times_all[i], px) is not None:
                        bite_last[id(worse)] = times_all[i]
            elif _stop_trade_active(dd_percent, dd_currency):
                worse = long_engine if fl_short > fl_long else short_engine
                worse._block_work_by_stop_trade = True
        return _PRELUDE_STEP

    def finish() -> None:
        # момент терминации по стоп-ауту (None = счёт дожил до конца ленты) -
        # вызывающие читают с любого из движков
        short_engine.stopped_out_at = _stopped_out[0]
        long_engine.stopped_out_at = _stopped_out[0]
        # Ядро-5: худший минутный уровень маржи (None = маржа не бралась
        # или стоп-аут-модель выключена)
        short_engine.min_margin_level_percent = _min_margin_lvl[0]
        long_engine.min_margin_level_percent = _min_margin_lvl[0]
        if ledger_sweep:
            _sweep_tick()  # последний прирост (закрытия финального тика)
            short_engine.ledger_withdrawn = long_engine.ledger_withdrawn = _withdrawn[0]
            short_engine.ledger_active_balance = long_engine.ledger_active_balance = _balance()

    acct = _InterleavedAccount()
    acct.tick_prelude = tick_prelude
    acct.finish = finish
    acct.guards = g
    acct.balance = _balance
    acct.account_equity = _account_equity
    acct.hedged_used_margin = _hedged_used_margin
    acct.latch_state = lambda: (st_pct_latched, st_money_latched)
    acct.bite_last = bite_last
    acct.time_keys = _minutes   # T-222: MinuteKeys, not a full-length array
    acct.stop_out_level_percent = stop_out_level_percent
    acct.ledger_sweep = ledger_sweep
    # копилка-свип вне прелюдии: fast-драйвер зовёт его сразу после шагов
    # тика, чтобы balance() для пересчёта гардовых порогов между визитами
    # был уже свипнутым (slow свипает на КАЖДОМ тике до гардов - между
    # мутацией и следующим визитом это одно и то же значение)
    acct.sweep = _sweep_tick if ledger_sweep else None
    return acct


def run_interleaved(
    short_engine: TickGridEngine,
    long_engine: TickGridEngine,
    ticks: pd.DataFrame,
    account_guards: AccountGuards | None = None,
    deposit: float = 10000.0,
    stop_out_level_percent: float | None = None,
    ledger_sweep: bool = False,
    resume: bool = False,
) -> tuple[list[GridCycleResult], list[GridCycleResult]]:
    """EA-faithful both-sides run: every tick is processed by the SHORT
    handler first, then the LONG one (entry_point.mqh:363/369), with the
    spread/vol cooldown timers shared file-scope between the sides - both
    engines must be constructed with the same GateTimers instance
    (shared_gates=), because that sharing is the entire point of this mode
    (see GateTimers; a49bc09e knee-7 post-mortem 2026-07-09).

    Requires a zero execution delay on both engines: with a nonzero delay a
    side skips ticks while its fill is in flight, which per-tick lockstep
    cannot represent. The A/B-vs-tester recipe (ENGINE_PARITY.md) runs
    delay 0/0 anyway; campaigns that want the delay keep the sequential
    per-side mode.

    account_guards (task #7): the EA's account-level tick_handler block
    (entry_point.mqh:283-361) runs here BEFORE the side handlers, exactly
    like the EA - one mutually-exclusive branch per tick: close-all, ELSE
    bite, ELSE stop-trade marks. See AccountGuards for semantics. None (the
    default) skips the block entirely - bit-identical to the guard-free
    driver. deposit only matters for the percent-scale thresholds.

    resume (T-221 carry-over): both engines were seeded from a previous
    run's boundary (engine/basket_state.apply_side_state) - passed straight
    to _prepare_run, which is where the whole treatment lives. Default False
    is byte-identical to before.

    Returns (short_cycles, long_cycles).
    """
    short_engine._prepare_run(ticks, resume=resume)
    long_engine._prepare_run(ticks, resume=resume)
    share_prepared_arrays(short_engine, long_engine)
    acct = _make_interleaved_account(
        short_engine, long_engine, ticks, account_guards, deposit,
        stop_out_level_percent, _in_run_sweep(ledger_sweep),      # T-600 E4: the mode string "none" is truthy; both interleaved drivers normalise it here
    )

    prelude = acct.tick_prelude
    step_short = short_engine._step_tick
    step_long = long_engine._step_tick
    for i in range(len(ticks)):
        outcome = prelude(i)
        if outcome == _PRELUDE_SKIP:
            continue
        if outcome == _PRELUDE_STOP:
            break

        nxt = step_short(i)
        if nxt != i + 1:
            raise RuntimeError(f"short side stepped {i}->{nxt}: lockstep broken")
        nxt = step_long(i)
        if nxt != i + 1:
            raise RuntimeError(f"long side stepped {i}->{nxt}: lockstep broken")
    acct.finish()
    return short_engine._finish_run(), long_engine._finish_run()
