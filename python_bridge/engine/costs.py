"""Swap and commission cost modeling, from the broker's own EURUSD symbol
specification (BrokerR-ECN, "Спецификация" screenshot, 2026-07-06):
swap type "in points" (not money), long swap -10, short swap +2.5,
Wednesday charged at 3x (Mon/Tue/Thu/Fri at 1x) - a standard MT5 triple-
swap-day convention for weekend rollover. Commission: "0.001 % в USD за
лот" charged "Немедленно за объем сделки, сделки входа/выхода" - 0.001% of
notional value (lot * contract_size * price), charged on BOTH the entry
AND exit deal separately, not just once per round trip.

Both were a real, confirmed gap before this module existed:
take_profit.py's level_without_loss_price() had a commission_and_swap_total
parameter, but nothing in the engine ever called it with a nonzero value,
and _close_all()'s actual realized-profit calculation (tick_core.py) never
referenced cost at all - found while chasing a ~19-day discrepancy between
this project's stop_out.py detection and the real MT5 Tester's actual
stop-out date for the same config, after fixing a separate realized-balance
bug closed most of that gap already (see stop_out.py's docstring).

Rollover time: MT5's standard convention is midnight (00:00) platform/
server time - specs.png shows swap VALUES and the Wednesday multiplier
table, not the rollover hour itself, so this is the best available
assumption (BrokerR, like most MT5 brokers, follows the platform default)
rather than a directly confirmed value.

NIGHT CALENDAR (2026-07-09, task #13, solved from six real a49bc09e
cycles decomposed against the agent log's own fills): rollovers happen on
TRADING midnights only - Sat 00:00 and Sun 00:00 do not exist (market
closed), the weekend is carried by the triple day. The triple charge
lands on the rollover at THURSDAY 00:00 (= Wednesday night - matches
symbol_info swap_rollover3days=3/Wednesday). The original port counted
every calendar midnight with x3 on Wed 00:00: a Thu->Mon cycle got 4
nights instead of 2 - exactly the -1.20$ drift of the 6-knee Jan 2->6
BUY cycle, and the uniform py-below-real per-cycle drift of the basket.
With market nights, three independent BUY cycles solve the long rate to
-9.97..-9.99 (= the spec's -10). The three SELL cycles solve the short
rate to +2.85 +/- 0.03 - NOT the +2.5 the live symbol_info reports; the
tester demonstrably charges ~2.85, so the default follows the fit (same
"trust the solved value over the spec sheet" precedent as the commission
proof of 2026-07-08)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .derived_prep import times_ns_i8

ROLLOVER_HOUR = 0  # midnight platform/server time - see module docstring


@dataclass
class SwapSettings:
    long_points_per_day: float = -10.0
    # symbol_info reports +2.5, but the tester demonstrably charges ~2.85
    # (three independent real cycles solve to 2.79-2.86; see module
    # docstring) - the model must match the tester, not the spec sheet
    short_points_per_day: float = 2.85
    wednesday_multiplier: float = 3.0


@dataclass
class CommissionSettings:
    percent_of_notional: float = 0.001  # specs.png: "0.001% в USD за лот", per deal (entry AND exit)


def _rollover_weights(open_time, close_time):
    """Yields (rollover_timestamp, weight) for every daily rollover (each
    at ROLLOVER_HOUR) strictly between open_time (exclusive) and
    close_time (inclusive), on TRADING midnights only: Sat 00:00/Sun 00:00
    never happen (market closed - the old every-calendar-midnight version
    double-charged weekend-spanning cycles), and the triple weekend charge
    lands on Thursday 00:00 (= Wednesday night, swap_rollover3days=
    Wednesday). Shared by swap_nights() (sums the weights, single rate)
    and swap_usd_by_night() (weights each rollover by ITS OWN conversion
    rate - see that function's docstring)."""
    open_ts = pd.Timestamp(open_time)
    close_ts = pd.Timestamp(close_time)
    if close_ts <= open_ts:
        return

    first_rollover = open_ts.normalize() + pd.Timedelta(hours=ROLLOVER_HOUR)
    if first_rollover <= open_ts:
        first_rollover += pd.Timedelta(days=1)

    rollover = first_rollover
    while rollover <= close_ts:
        day = rollover.dayofweek  # Monday=0 ... Sunday=6
        if day == 3:  # Thursday 00:00 = Wednesday night: triple
            yield rollover, 3.0
        elif day not in (5, 6):  # no Sat/Sun rollovers
            yield rollover, 1.0
        rollover += pd.Timedelta(days=1)


def swap_nights(open_time, close_time) -> float:
    """Number of daily rollovers (weighted, Wednesday counts 3x) strictly
    between open_time (exclusive) and close_time (inclusive). A position
    opened and closed before ever crossing a rollover accrues 0 - matches
    real MT5 (no swap on a same-session trade). See _rollover_weights()
    for the exact rollover-selection rule."""
    return sum(w for _, w in _rollover_weights(open_time, close_time))


def swap_usd(open_time, close_time, lot: float, is_buy: bool, point_size: float, contract_size: float,
             settings: SwapSettings) -> float:
    points_per_day = settings.long_points_per_day if is_buy else settings.short_points_per_day
    nights = swap_nights(open_time, close_time)
    return lot * points_per_day * point_size * contract_size * nights


def swap_usd_by_night(open_time, close_time, lot: float, is_buy: bool, point_size: float,
                       rate_at, settings: SwapSettings) -> float:
    """Like swap_usd(), but for a cross-currency portfolio leg whose
    contract_size moves night to night: each rollover is converted at the
    rate active AT THAT ROLLOVER (rate_at(rollover_timestamp) -> float),
    not one snapshot applied to the whole holding period. swap_usd()
    itself stays the single-rate default (see order_cost_usd's
    swap_rate_at param) - real brokers settle swap once per rollover, at
    that rollover's own rate, so this is the tick-accurate model for a
    multi-night cross/JPY leg (2026-07-16, task #60 - the same staleness
    class as the entry-commission fix, task #58)."""
    points_per_day = settings.long_points_per_day if is_buy else settings.short_points_per_day
    return sum(lot * points_per_day * point_size * rate_at(rollover) * weight
               for rollover, weight in _rollover_weights(open_time, close_time))


def cross_currency_contract_rate_at(conversion_ticks, inverse: bool, native_contract: float, is_buy: bool):
    """Returns Callable[[timestamp], float]: a cross-currency symbol's own
    contract_size (native_contract * the profit-currency->USD rate) AS IT
    WOULD READ at an arbitrary instant - the flat (single-symbol) twin of
    engine/portfolio.py::_make_swap_rate_at's `_rate_at(when)` closure
    (task #60/#105's proven per-rollover swap formula, verified live
    against MT5's order_calc_profit() - see that function's docstring and
    ENGINE_PARITY.md §8.3), DELIBERATELY REIMPLEMENTED here rather than
    imported: portfolio.py's run_portfolio() path is already fixed and
    verified (task #105, commit c2cfa23) and out of scope for this change,
    so this mirrors its formula instead of adding a new caller to that
    module.

    Built for loadtest/supervisor_worker.py + remote/remote_worker.py's
    run_one_trial() (task #106): SymbolSpec.usd_per_unit_per_lot prices a
    cross-currency symbol (profit currency != account currency, e.g.
    USDCAD/GBPJPY/AUDNZD) at whatever the conversion rate happened to be
    WHEN THE SPEC CACHE WAS LAST FETCHED - an operational accident
    unrelated to the backtest window, which can be years stale (confirmed:
    USDCAD's cached spec was fetched 2026-07-10, applied uniformly to a
    January 2025 backtest 1.5 years earlier). This function instead prices
    at a rate looked up from the SAME conversion pair's own historical
    ticks for the window under test, evaluated once at the window's start
    for the engine's (otherwise-static) contract_size field - see
    run_one_trial's own call site for why a per-tick dynamic contract_size
    (portfolio.py's approach) is not used here: VectorizedTickGridEngine's
    interval-jumping search assumes a FIXED contract_size between state
    transitions, so per-tick repricing would need a much more invasive
    change to that engine class. Also wired as the engine's `_swap_rate_at`
    hook (already supported by TickGridEngine unchanged since task #60),
    so swap specifically still prices EACH rollover at ITS OWN rate rather
    than one static snapshot for the whole holding period - the dominant
    remaining error source for multi-night cycles even after the
    contract_size snapshot itself stops being stale.

    conversion_ticks: anything duck-typing a ticks DataFrame's column
    access (["time"].values / ["bid"|"ask"].to_numpy()) - a plain
    DataFrame or tick_cache.TickArrays both work, same as every other
    tick-window consumer in this codebase.
    inverse: True when conversion_ticks quotes the profit currency PER USD
    (e.g. USDJPY for a JPY-profit symbol, USDCAD for CAD - basket_builder.
    conversion_rule_for_currency's own convention), False when it quotes
    USD per unit of the profit currency directly (e.g. GBPUSD, AUDUSD).
    native_contract: the symbol's own trade_contract_size (SymbolSpec.
    contract_size) - the profit-currency-denominated contract before
    conversion, e.g. 100000 USD/lot for USDCAD.
    is_buy: which side's bid/ask pick to use - use_ask = is_buy != inverse,
    the same direction rule as _make_swap_rate_at/ConversionFeed."""
    # T-222: a VIEW, not the old .astype("datetime64[ns]").astype("int64")
    # chain - that built two private full-length copies of the conversion
    # tape (19.3 bytes per tick per worker) for integers the mmap already
    # holds. Same numbers, so the searchsorted below is unchanged.
    conv_times = times_ns_i8(conversion_ticks["time"].values)
    use_ask = is_buy != inverse
    prices = conversion_ticks["ask"].to_numpy() if use_ask else conversion_ticks["bid"].to_numpy()

    def _rate_at(when) -> float:
        t = np.datetime64(pd.Timestamp(when)).astype("datetime64[ns]").view("int64")
        idx = max(int(np.searchsorted(conv_times, t, side="right")) - 1, 0)
        raw = prices[idx]
        rate = (1.0 / raw) if inverse else raw
        return rate * native_contract

    return _rate_at


class ContractRateFeed:
    """cross_currency_contract_rate_at() as an object with a VECTORIZED twin
    (T-465, 2026-09-27): this side's USD contract - native_contract times the
    profit-currency->USD rate - at any instant.

    __call__(when) -> float is the closure's own arithmetic line for line (same
    forward-fill, same (1/raw)*native order), so a scalar call returns the
    identical float. at(times) -> ndarray answers a whole ascending array of
    instants in one searchsorted, which is what a per-tick conversion of tens of
    millions of floating marks needs (supervisor_worker's fast path marks the
    equity floor and the hourly curves at the rate of every tick, the way the
    terminal marks an open position).

    Built only by the fast worker path, as the engine's _deal_rate_at; the
    closure stays the swap/guard hook everywhere, unchanged. Kept separate on
    purpose: an object holding the tape would pickle it into a checkpoint,
    where the closure never pickled at all."""

    __slots__ = ("_times", "_prices", "_inverse", "_native")

    def __init__(self, conversion_ticks, inverse: bool, native_contract: float, is_buy: bool):
        self._times = times_ns_i8(conversion_ticks["time"].values)
        use_ask = is_buy != inverse
        self._prices = (conversion_ticks["ask"].to_numpy() if use_ask
                        else conversion_ticks["bid"].to_numpy())
        self._inverse = inverse
        self._native = native_contract

    def __call__(self, when) -> float:
        t = np.datetime64(pd.Timestamp(when)).astype("datetime64[ns]").view("int64")
        idx = max(int(np.searchsorted(self._times, t, side="right")) - 1, 0)
        raw = self._prices[idx]
        rate = (1.0 / raw) if self._inverse else raw
        return rate * self._native

    def at(self, times) -> np.ndarray:
        """Vectorized __call__ for an array of datetime64 instants (any unit).

        An ASCENDING array (a tick chunk, a row of hour edges - every caller)
        is searched only inside the slice of the tape it spans: the same
        indices, found in a few million entries instead of the whole
        multi-year tape. Anything else takes the plain full search."""
        t = np.asarray(times)
        t = t.astype("datetime64[ns]").view("int64") if t.dtype.kind == "M" else t.astype(np.int64)
        if len(t) > 1 and bool(np.all(t[1:] >= t[:-1])):
            lo = max(int(np.searchsorted(self._times, t[0], side="right")) - 1, 0)
            hi = int(np.searchsorted(self._times, t[-1], side="right"))
            idx = np.searchsorted(self._times[lo:hi], t, side="right") - 1 + lo
        else:
            idx = np.searchsorted(self._times, t, side="right") - 1
        np.clip(idx, 0, None, out=idx)
        raw = self._prices[idx]
        rate = (1.0 / raw) if self._inverse else raw
        return rate * self._native


def commission_usd(lot: float, price: float, contract_size: float, settings: CommissionSettings) -> float:
    """One deal's worth (entry OR exit) - the caller applies this twice per
    order (its own open AND close price), matching specs.png's "entry/exit
    deals" wording literally rather than assuming one flat round-trip
    figure."""
    notional = lot * contract_size * price
    return -abs(notional * settings.percent_of_notional / 100.0)


# Diagnostic only (core #108 night run, 2026-07-22): NEVOD_COST_STATS names a
# file each engine appends its own realised cost totals to at the end of a run
# - swap, commission and how many lot-nights they were charged over. The
# tester reports only a NET profit, so the only way to compare cost models is
# to measure ours and subtract: MT5's own total costs are recoverable from the
# agent log (gross from the fills, minus the reported net), and this is the
# other half of that subtraction.
import os as _os
_COST_STATS_ON = bool(_os.environ.get("NEVOD_COST_STATS"))
_COST_STATS = {"swap": 0.0, "commission": 0.0, "lot_nights": 0.0, "orders": 0}


def cost_stats_snapshot() -> dict:
    return dict(_COST_STATS)


def order_cost_usd(open_time, close_time, open_price: float, close_price: float, lot: float, is_buy: bool,
                    point_size: float, contract_size: float,
                    swap_settings: SwapSettings | None, commission_settings: CommissionSettings | None,
                    open_contract_size: float | None = None, swap_rate_at=None,
                    round_to_cents: bool = False) -> float:
    """Total swap + commission (both legs) for one order's full lifetime -
    always <= 0 for commission, sign varies for swap depending on direction
    (see SwapSettings). None for either settings object disables that
    component (e.g. commission_settings=None charges no commission).

    open_contract_size: the rate the ENTRY deal's commission was actually
    charged at (real brokers lock that dollar amount in the moment the
    order opens - it does not drift with later cross-rate moves). Defaults
    to `contract_size` (the caller's current/close-time value) so a caller
    that never passes it - i.e. every single-symbol run, where the rate
    never moves - gets byte-identical behavior to before this parameter
    existed. Only portfolio.py's cross-currency legs actually pass a value
    that differs from contract_size (see ENGINE_PARITY.md §8.3).

    swap_rate_at: optional Callable[[timestamp], float] - when given, swap
    is computed night-by-night via swap_usd_by_night() (each rollover at
    ITS OWN rate) instead of swap_usd()'s single contract_size snapshot.
    None (default) preserves the exact pre-existing single-rate behavior
    for every non-portfolio caller (task #60, same staleness class as
    open_contract_size above).

    round_to_cents (task #39, 2026-07-26): the MT5 tester - and any real
    broker's ledger - books money in CENTS: commission rounded per DEAL,
    swap rounded per position. Probe-verified with cost_probe.mq5 on
    CHFJPY/CADJPY (per-deal comm -0.11 for a model 0.1124, -0.01 for
    0.0071); on a small-lot CADJPY year-chain the unrounded model
    UNDER-charges commission ~24% ($18/yr). DEFAULT TRUE since 2026-08-18
    (operator decision, paired with mt5_price_rounding): the determinism
    anchor was re-taken for it, not protected from it - on the gate window
    the pair moves EURUSD 677.23 -> 677.83 (+0.09%) with trades and drawdown
    unchanged. Still per-config via EngineSettings.round_costs_to_cents."""
    if open_contract_size is None:
        open_contract_size = contract_size
    swap_part = 0.0
    if swap_settings is not None:
        if swap_rate_at is not None:
            swap_part = swap_usd_by_night(open_time, close_time, lot, is_buy, point_size, swap_rate_at, swap_settings)
        else:
            swap_part = swap_usd(open_time, close_time, lot, is_buy, point_size, contract_size, swap_settings)
        if round_to_cents:
            swap_part = round(swap_part, 2)
    total = swap_part
    if commission_settings is not None:
        c1 = commission_usd(lot, open_price, open_contract_size, commission_settings)
        c2 = commission_usd(lot, close_price, contract_size, commission_settings)
        if round_to_cents:
            c1, c2 = round(c1, 2), round(c2, 2)
        # sequential adds, NOT c1+c2: flag-OFF float association must stay
        # byte-identical to the pre-flag code (determinism anchor)
        total += c1
        total += c2
    if _COST_STATS_ON:
        _COST_STATS["swap"] += swap_part
        _COST_STATS["commission"] += total - swap_part
        _COST_STATS["lot_nights"] += lot * swap_nights(open_time, close_time)
        _COST_STATS["orders"] += 1
    return total
