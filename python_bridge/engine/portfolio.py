# -*- coding: utf-8 -*-
"""Portfolio mode (task #26 / PLAN_CORE §1, 2026-07-10): K symbols x 2 sides
on ONE shared account - the multi-pair setup Старик actually traded, which
the MT5 tester cannot represent (one pass = one chart).

Model. Each leg is a (short_engine, long_engine) pair over its own tick
stream, exactly like run_interleaved(); the portfolio driver merges the K
streams into one chronological event loop and gives every engine an
ACCOUNT-level view over ALL legs:

- balance   = deposit + sum of every engine's realized_total - копилка;
- equity    = balance + accrued open costs + floating of every leg, each
  marked at ITS OWN last-seen tick (between a leg's ticks its quote simply
  hasn't moved - that IS the latest quote at account time);
- margin    = sum of per-leg hedged used margin (the MT5 hedged rule per
  symbol, same math as run_interleaved's _hedged_used_margin);
- stop-out  = the tester's first-tick-of-a-new-minute check (#29/#35
  semantics: level <= threshold -> index sweep over the combined order
  list of ALL legs, oldest first, then termination of the WHOLE test);
- копилка   = one ledger sweep over the combined realized total;
- guards    = per-leg AccountGuards, like one EA instance per chart: each
  reads its OWN legs' floating but the SHARED account balance
  (layer_account queries account-wide balance, its orders by magic).

MERGE ORDER RULE (fixed, deterministic): events are ordered by tick time;
ticks with EQUAL times are processed in the order their legs appear in the
`legs` list (stable sort), and within a leg SHORT steps before LONG exactly
like run_interleaved. Pass the legs in a fixed order and equal-time ties
replay identically forever.

CROSS-PROFIT CONVERSION (continuous, replaces the static
tick_value/tick_size snapshot of SymbolSpec.usd_per_unit_per_lot): a leg
whose profit currency is not USD carries a ConversionFeed - the tick
stream of its conversion pair. On every visited tick of that leg the
driver re-marks each side's contract_size to native * rate (or
native / rate for USD-base feeds like USDJPY), and bumps _basket_ver so
the TP caches recompute. Because the engine reads contract_size at USE
time everywhere (floating, cycle close, swap, commission), one
substitution converts the whole profit surface.

FIXED 2026-07-16 - profit conversion now picks the correct side of the
conversion pair's spread. Verified live against MT5's own
order_calc_profit() (BrokerR-ECN demo): a BUY position's profit-
currency->USD conversion matches the feed's ASK when direct (e.g. GBPUSD
for EURGBP's GBP profit) or its BID when inverse (e.g. USDJPY for a
JPY-profit leg); a SELL position takes the opposite pick - a full bid/ask
flip keyed on the ORIGINAL position's OWN direction, not on whether it is
winning or losing. This was previously documented as "a sub-pip effect"
before ever being checked against the live terminal - it is not: the gap
is the conversion pair's whole spread, systematically biased one way for
the long side and the other way for the short side of the SAME leg. Fix:
short_engine and long_engine now mark contract_size independently
(_prepare_conversion/_apply_conversion split the feed into
_conv_rates_buy/_conv_rates_sell); _leg_hedged_used_margin's uncovered-
volume term now prices at whichever side actually holds it (previously
harmless, since the two contract_sizes were always kept in lockstep).
Margin conversion (margin_hedged) is UNCHANGED - deliberately still one
shared rate, since order_calc_margin returned identical figures for BUY
and SELL in the same live check. Full writeup: ENGINE_PARITY.md §8.3.

FIXED 2026-07-16 (task #60, found while reviewing what else could share
the entry-commission bug's staleness class): swap used ONE contract_size
snapshot for an order's WHOLE holding period, even though real swap
settles per ROLLOVER at that rollover's own rate - a multi-night
cross-currency leg's swap used to silently reprice every already-settled
night whenever the conversion feed moved before the order closed.
TickGridEngine._swap_rate_at (None by default, bit-identical to before)
now lets a caller supply a Callable[[timestamp], float]; when wired,
_swap_cost() routes through costs.py's new swap_usd_by_night() (weights
EACH rollover - _rollover_weights(), shared with swap_nights() - by its
own rate) instead of swap_usd()'s single-rate formula. portfolio.py wires
short_engine/long_engine independently via _make_swap_rate_at(), same
BUY/SELL bid/ask direction rule as the profit fix above (queries the
ConversionFeed directly at the rollover instant, not the leg-tick-
forward-filled arrays used for profit/commission - a rollover rarely
lands exactly on a leg tick).

FIXED 2026-07-18 (task #62/#65 core bug-hunt): margin_hedged used to
convert through the LEG'S PROFIT-currency feed (`conversion` above) -
this project's margin model had always treated "margin currency" and
"profit currency" as the same thing, which real MT5 does not (margin
currency is the traded symbol's BASE currency, profit currency is its
QUOTE currency - they differ for every cross pair, e.g. EURGBP margins
in EUR but pays profit in GBP). The 2026-07-16 fix-up entry above
judged this "low-priority" from EURGBP's own live check (EUR/USD vs
GBP/USD, sub-cent difference) - task #62's live GBPJPY A/B probe (a
real MT5 pass vs this engine, both on the identical .set) found that
judgment did NOT generalize: GBP's own USD rate (~1.27) vs the JPY-based
rate the old code substituted (~1/150 ≈ 0.0067) differ by ~190x, not
sub-cent, for any base/quote pair whose two currencies aren't both
"EUR-scale" majors against USD. PortfolioLeg gained a SEPARATE
`margin_conversion` field (SymbolSpec.currency_margin's own conversion
rule, via basket_builder.conversion_rule_for_currency - same table
`conversion` above already uses for currency_profit, just keyed on the
margin currency instead); None means margin currency IS USD (no
conversion needed at all, NOT "reuse the profit feed" - that was the
bug). See PortfolioLeg.margin_conversion's own docstring for the field,
_prepare_conversion/_apply_conversion for the mechanics.

FIXED 2026-07-16 (same session): entry commissions used to realize at
the CLOSE-time rate instead of the entry-time one (Order had no memory
of the rate its own entry deal was actually charged at).
Order.open_contract_size now snapshots engine.contract_size the moment
an order opens; every entry-leg commission call (_basket_entries' TP
no-loss line, _accrued_open_costs, _accumulate_cost_split,
order_cost_usd) reads it via TickGridEngine._entry_contract_size()
instead of the engine's current contract_size. Exit-leg commission and
swap are unaffected (correctly use the current/close-time rate, matching
how a broker settles them) - see ENGINE_PARITY.md §8.3 and orders.py's
Order.open_contract_size docstring.

ALREADY CORRECT (audited, not a bug): a leg's floating_pnl_curve
(diagnostics only) does NOT lazily mark historical points at the final
rate - _apply_conversion runs before the same tick's _step_tick records
the curve point, so every point is genuinely priced at its own tick's
rate. See tests/test_portfolio.py::
test_conversion_floating_curve_marks_each_tick_at_its_own_rate.

NOT modeled yet (deliberate v1 scope, see PLAN_CORE): MaxPairBlock /
currency_block first-order gating across legs (gating.py no-op stays),
and the fast event-driven port - this is the slow reference driver, the
portfolio twin of run_interleaved.

Validation contract (tests/test_portfolio.py):
- K=1 == run_interleaved bit-for-bit, with guards/stop-out/копилка/costs;
- K legs that never interact (fixed lots, no guards, no stop-out, ample
  margin) == the per-leg run_interleaved results bit-for-bit.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .derived_prep import MinuteKeys, times_ns_i8
from .orders import GridCycleResult
from .tick_core import (
    _PRELUDE_SKIP,
    _PRELUDE_STEP,
    _PRELUDE_STOP,
    AccountGuards,
    TickGridEngine,
    share_prepared_arrays,
)


@dataclass
class ConversionFeed:
    """Profit-currency -> USD conversion source for one cross/JPY leg.

    ticks: the conversion pair's tick DataFrame (time/bid/ask, ascending).
    inverse=False: USD = profit_ccy * rate  (feed quotes USD per unit of
        the profit currency, e.g. GBPUSD for EURGBP's GBP profit);
    inverse=True:  USD = profit_ccy / rate  (feed quotes the profit
        currency per USD, e.g. USDJPY for any JPY-profit leg).
    Ticks of the leg BEFORE the feed's first tick use the feed's first
    rate (a warmup approximation - feed windows should cover the leg's)."""

    ticks: pd.DataFrame
    inverse: bool = False


@dataclass
class PortfolioLeg:
    """One symbol of the portfolio: an engine pair over its tick stream.

    Engines are constructed exactly as for run_interleaved (delay 0/0,
    one shared GateTimers PER LEG - the EA's file-scope timers are
    per-chart, so legs must NOT share them across symbols). With a
    ConversionFeed, construct the engines with the NATIVE
    trade_contract_size / margin_hedged (profit-currency units): the
    driver re-marks them to USD continuously."""

    symbol: str
    short_engine: TickGridEngine
    long_engine: TickGridEngine
    ticks: pd.DataFrame
    account_guards: AccountGuards | None = None
    conversion: ConversionFeed | None = None
    # margin-currency conversion feed (task #62/#65 core fix, 2026-07-18) -
    # SEPARATE from `conversion` above. Real MT5 margin is denominated in
    # the traded symbol's MARGIN currency (its BASE currency, e.g. GBP for
    # GBPJPY - SymbolSpec.currency_margin, fetched live from the broker),
    # which generally differs from the PROFIT currency `conversion` above
    # converts (JPY for GBPJPY) - a real, live-MT5-confirmed gap found via
    # task #62's A/B probe (a live GBPJPY portfolio leg diverged -79% from
    # a real MT5 pass; GBP's own USD rate is ~190x the JPY-based rate the
    # old code substituted, since it reused the profit feed for margin
    # too). None = margin currency IS USD (e.g. a USDJPY leg's own margin
    # needs no conversion, only its profit does) - NOT "reuse the profit
    # feed", the exact bug this field exists to stop reintroducing.
    margin_conversion: ConversionFeed | None = None

    # --- driver-private runtime state (filled by run_portfolio) ---
    _cur_idx: int = field(default=0, repr=False)
    _minutes: "MinuteKeys | None" = field(default=None, repr=False)
    # per-leg-tick index into the conversion feed (ffill target) - buy/sell
    # rates change exactly when this changes, so it alone gates re-marking
    _conv_idx: np.ndarray | None = field(default=None, repr=False)
    # profit-conversion rates, ALREADY side-split (see _prepare_conversion's
    # docstring for why buy and sell need different bid/ask picks)
    _conv_rates_buy: np.ndarray | None = field(default=None, repr=False)
    _conv_rates_sell: np.ndarray | None = field(default=None, repr=False)
    # margin conversion stays ONE shared rate (real MT5's order_calc_margin
    # is direction-independent - verified 2026-07-16, see ENGINE_PARITY.md
    # §8.3) - same formula this project used before the buy/sell split.
    # Sourced from margin_conversion (its OWN feed/index), NOT `conversion`
    # - see that field's docstring for why they can genuinely differ.
    _conv_rates_margin: np.ndarray | None = field(default=None, repr=False)
    # margin feed's own ffill index - independent of _conv_idx above since
    # the two feeds (e.g. USDJPY for profit, GBPUSD for margin) tick on
    # their own schedules and must each gate re-marking on their own change
    _margin_conv_idx: np.ndarray | None = field(default=None, repr=False)
    _native_contract: float = field(default=0.0, repr=False)
    _native_mh: float = field(default=0.0, repr=False)
    _cur_conv_idx: int = field(default=-1, repr=False)
    _cur_margin_conv_idx: int = field(default=-1, repr=False)


def _validate_legs(legs: list[PortfolioLeg]) -> None:
    if not legs:
        raise ValueError("run_portfolio needs at least one PortfolioLeg")
    lev = legs[0].short_engine.account_leverage
    seen_gates: list = []
    for leg in legs:
        se, le = leg.short_engine, leg.long_engine
        if len(leg.ticks) == 0:
            raise ValueError(f"leg {leg.symbol}: empty tick stream")
        if se.is_buy or not le.is_buy:
            raise ValueError(f"leg {leg.symbol}: pass (short_engine, long_engine) in that order")
        for eng in (se, le):
            if eng.delay_model.min_ms != 0 or eng.delay_model.max_ms != 0:
                raise ValueError(
                    f"leg {leg.symbol}: run_portfolio requires ExecutionDelayModel(min_ms=0, max_ms=0)")
            if eng.account_leverage != lev:
                raise ValueError("all legs must share one account_leverage")
        if se._gates is not le._gates:
            raise ValueError(f"leg {leg.symbol}: both engines must share one GateTimers instance (shared_gates=...)")
        for g in seen_gates:
            if se._gates is g:
                raise ValueError(
                    f"leg {leg.symbol}: GateTimers shared ACROSS legs - the EA's cooldown timers are "
                    "per-chart file-scope globals, give every leg its own instance")
        seen_gates.append(se._gates)
        if se.contract_size != le.contract_size or se.margin_hedged != le.margin_hedged:
            raise ValueError(f"leg {leg.symbol}: both engines must share one symbol (contract_size/margin_hedged)")


def _build_merged_events(legs: list[PortfolioLeg]) -> tuple[np.ndarray, np.ndarray]:
    """(ev_leg, ev_idx): the chronological event stream over all legs'
    ticks. kind='stable' sort + legs concatenated in list order = the fixed
    equal-time rule from the module docstring."""
    times = [leg.ticks["time"].values.astype("datetime64[ns]").astype("int64") for leg in legs]
    ev_leg = np.concatenate([np.full(len(t), k, dtype=np.int8) for k, t in enumerate(times)])
    ev_idx = np.concatenate([np.arange(len(t), dtype=np.int64) for t in times])
    order = np.argsort(np.concatenate(times), kind="stable")
    return ev_leg[order], ev_idx[order]


def _prepare_conversion(leg: PortfolioLeg) -> None:
    """Precompute the per-tick conversion rates for the leg.

    BUY and SELL need DIFFERENT bid/ask picks of the conversion pair -
    verified live against MT5's own order_calc_profit() (BrokerR-ECN
    demo, 2026-07-16): a BUY position's profit-currency->USD conversion
    matches the feed's ASK when the feed is direct (e.g. GBPUSD for
    EURGBP's GBP profit) or its BID when the feed is inverse (e.g. USDJPY
    for a JPY-profit leg); a SELL position takes the opposite pick. This
    is a full bid/ask flip driven by the ORIGINAL position's own
    direction (not by whether the trade is winning or losing) - NOT the
    "sub-pip effect" this module's docstring used to guess it was before
    this was actually checked against the live terminal. Rule:
    use_ask = is_buy XOR inverse.

    Margin conversion is NOT direction-split: MT5's order_calc_margin
    returns the identical figure for BUY and SELL (checked the same
    session) - margin stays on a single shared rate. Sourced from
    leg.margin_conversion (task #62/#65 core fix, 2026-07-18), NOT this
    profit feed - see PortfolioLeg.margin_conversion's docstring for why
    reusing the profit feed for margin was a real, live-MT5-confirmed
    bug for any leg where margin currency != profit currency (i.e. base
    currency != quote currency - true for every cross/JPY pair)."""
    feed = leg.conversion
    # T-222: VIEWS, not astype chains. Each `.astype("datetime64[ns]")
    # .astype("int64")` built two private full-length copies (a transient
    # and the result) of a tape that is already an mmap shared by every
    # worker on the box - 19.3 bytes per tick for the conversion tape and
    # 8 more for the leg's own, in EVERY process. Identical integers.
    conv_times = times_ns_i8(feed.ticks["time"].values)
    conv_bids = feed.ticks["bid"].to_numpy()
    conv_asks = feed.ticks["ask"].to_numpy()
    if len(conv_times) == 0:
        raise ValueError(f"leg {leg.symbol}: empty ConversionFeed")
    leg_times = times_ns_i8(leg.ticks["time"].values)
    idx = np.searchsorted(conv_times, leg_times, side="right") - 1
    np.clip(idx, 0, None, out=idx)
    bids = conv_bids[idx]
    asks = conv_asks[idx]

    buy_raw, sell_raw = (asks, bids) if not feed.inverse else (bids, asks)
    if feed.inverse:
        buy_raw = 1.0 / buy_raw
        sell_raw = 1.0 / sell_raw

    leg._conv_idx = idx
    leg._conv_rates_buy = buy_raw
    leg._conv_rates_sell = sell_raw
    leg._native_contract = leg.short_engine.contract_size
    leg._native_mh = leg.short_engine.margin_hedged
    leg._cur_conv_idx = -1  # forces the first visited tick to mark

    if leg.margin_conversion is not None:
        mfeed = leg.margin_conversion
        m_times = times_ns_i8(mfeed.ticks["time"].values)
        if len(m_times) == 0:
            raise ValueError(f"leg {leg.symbol}: empty margin ConversionFeed")
        m_idx = np.searchsorted(m_times, leg_times, side="right") - 1
        np.clip(m_idx, 0, None, out=m_idx)
        margin_raw = mfeed.ticks["bid"].to_numpy()[m_idx]
        if mfeed.inverse:
            margin_raw = 1.0 / margin_raw
        leg._margin_conv_idx = m_idx
        leg._conv_rates_margin = margin_raw
    else:
        # margin currency IS USD (e.g. a USDJPY leg) - no conversion, not
        # "reuse the profit feed's rate" (that was the bug). A constant
        # index (never changes) means the skip-optimization in
        # _apply_conversion never re-triggers on margin's account alone.
        leg._margin_conv_idx = np.zeros(len(leg_times), dtype=np.int64)
        leg._conv_rates_margin = np.ones(len(leg_times), dtype=np.float64)
    leg._cur_margin_conv_idx = -1  # forces the first visited tick to mark

    # Per-night swap rate lookups (task #60): unlike buy_raw/sell_raw above
    # (forward-filled to the LEG's own tick positions, indexed 0..len(leg
    # ticks)), these look up the CONVERSION FEED directly at an ARBITRARY
    # timestamp (a rollover instant, which rarely lands exactly on a leg
    # tick) - same bid/ask direction rule, evaluated on demand instead of
    # precomputed. Wired onto each side's engine (short=SELL, long=BUY) so
    # multi-night swap prices each rollover at ITS OWN rate instead of one
    # snapshot for the whole holding period (the same staleness class the
    # entry-commission fix, task #58, closed for commission).
    leg.short_engine._swap_rate_at = _make_swap_rate_at(feed, is_buy=False, native_contract=leg._native_contract)
    leg.long_engine._swap_rate_at = _make_swap_rate_at(feed, is_buy=True, native_contract=leg._native_contract)


def _make_swap_rate_at(feed: ConversionFeed, is_buy: bool, native_contract: float):
    """Returns Callable[[timestamp], float]: this side's contract_size, AS
    IT WOULD READ at a given rollover instant, for costs.py's
    swap_usd_by_night() to plug into the exact slot swap_usd() fills with
    `contract_size` (see that function's docstring) - the feed's ASK when
    direct and BUY (or inverse and SELL), else its BID (mirrors
    _prepare_conversion's buy_raw/sell_raw XOR rule: use_ask = is_buy XOR
    inverse), multiplied by native_contract - literally the same formula
    _apply_conversion() uses for `eng.contract_size` on every visited tick
    (`leg._native_contract * rate`), just evaluated on demand at an
    arbitrary timestamp instead of the leg's own tick grid.

    FIXED 2026-07-18 (task #105 flea-catching campaign): this used to
    return the bare conversion RATE (e.g. ~0.69 for CAD->USD) without the
    native_contract factor - costs.py's swap_usd_by_night() formula is
    structurally `lot * points_per_day * point_size * <this> * weight`,
    the exact same shape as swap_usd()'s `... * contract_size * nights`,
    so a bare rate (rather than a contract-size-scale number) silently
    undercharged every cross-currency leg's per-night swap by a factor of
    ~native_contract (100000 for a standard lot) - i.e. to within
    noise, NO swap at all on the per-night path. Invisible in
    tests/test_costs.py's and tests/test_portfolio.py's own unit tests
    for task #60 because both hand-computed their "expected" values with
    the same missing factor, so they validated the per-rollover WEIGHTING
    logic correctly but never caught the missing contract_size scale (see
    those tests' 2026-07-18 update). Found via task #105's real-MT5 flea
    hunt: USDCAD's per-cycle residual (~$9.84 across 72 matched cycles,
    concentrated in a few deep multi-day SELL baskets crossing a Wednesday
    triple-swap night) matched this bug's signature exactly - swap_short
    is negative (a cost), so undercharging it made python's SELL-cycle
    profit systematically too HIGH, while swap_long is positive (a
    credit), so undercharging it made BUY-cycle profit slightly too LOW -
    both signs observed in the real diff."""
    conv_times = times_ns_i8(feed.ticks["time"].values)   # T-222: view, not copy
    use_ask = is_buy != feed.inverse
    prices = feed.ticks["ask"].to_numpy() if use_ask else feed.ticks["bid"].to_numpy()
    inverse = feed.inverse

    def _rate_at(when) -> float:
        t = np.datetime64(pd.Timestamp(when)).astype("datetime64[ns]").view("int64")
        idx = max(int(np.searchsorted(conv_times, t, side="right")) - 1, 0)
        raw = prices[idx]
        rate = (1.0 / raw) if inverse else raw
        return rate * native_contract

    return _rate_at


def _apply_conversion(leg: PortfolioLeg, i: int) -> None:
    # NB: _conv_rates_buy/_sell/_margin are already forward-filled to the
    # LEG's own tick positions (same shape as leg.ticks, built via
    # conv_bids/conv_asks[idx] in _prepare_conversion) - index by i, the
    # leg tick position, not by leg._conv_idx[i]/_margin_conv_idx[i] (each
    # feed's OWN tick position, only used to detect when ITS rate moved).
    #
    # Two INDEPENDENT feeds since the margin-currency fix (task #62/#65,
    # 2026-07-18): the profit feed (e.g. USDJPY) and the margin feed (e.g.
    # GBPUSD) tick on their own schedules, so BOTH indices must be checked
    # - skipping on only one could silently miss a margin-only (or
    # profit-only) rate change.
    j = leg._conv_idx[i]
    jm = leg._margin_conv_idx[i]
    if j == leg._cur_conv_idx and jm == leg._cur_margin_conv_idx:
        return
    leg._cur_conv_idx = j
    leg._cur_margin_conv_idx = jm
    mh = leg._native_mh * leg._conv_rates_margin[i]
    for eng, rate in ((leg.short_engine, leg._conv_rates_sell[i]),
                      (leg.long_engine, leg._conv_rates_buy[i])):
        eng.contract_size = leg._native_contract * rate
        eng.margin_hedged = mh
        # contract feeds the TP fixed point through the USD cost terms -
        # the (_tp_ver/_stp_ver vs _basket_ver) caches must recompute
        eng._basket_ver += 1
        # _costs_ver is deliberately NOT bumped here, and the accrued-cost
        # memo is deliberately NOT dropped (T-052, 2026-08-15). This re-mark
        # changes contract_size, and the accrued cost does not depend on it:
        # an entry commission was charged at o.open_contract_size, the rate
        # AT ENTRY stored on the order itself, and a portfolio leg's swap is
        # summed by swap_usd_by_night at each ROLLOVER'S OWN rate (this leg
        # always has _swap_rate_at wired - that is what makes it a portfolio
        # leg). Dropping the memo here fired on 74-100% of a converted leg's
        # ticks and forced _rollover_weights to re-walk every night since
        # each order opened, a cost proportional to the SUM OF ORDER AGES.


class _LegGuardState:
    """Per-leg guard latches - one EA instance's file-scope state."""

    __slots__ = ("st_pct_latched", "st_money_latched", "bite_last_short", "bite_last_long")

    def __init__(self, leg: PortfolioLeg):
        self.st_pct_latched = False
        self.st_money_latched = False
        # "run start" for the bite timers = the side's first LIVE tick
        # (deferred-start engines arm from start_time, like run_interleaved)
        times = leg.short_engine._rt_times
        n = len(times)
        self.bite_last_short = times[min(leg.short_engine._rt_start_idx, n - 1)] if n else None
        self.bite_last_long = times[min(leg.long_engine._rt_start_idx, n - 1)] if n else None


def reconvert_cycles_fast(cycles, conv_ticks, inverse: bool,
                          static_usd_per_unit: float, native_contract: float = 100000.0,
                          end_time=None) -> float:
    """FAST contemporaneous conversion (core #108 UPDATE 26/27; per DEAL since
    T-465, 2026-09-27).

    The vectorized fast-interleaved engine runs a non-USD-profit leg in
    STATIC USD units (contract_size = SymbolSpec.usd_per_unit_per_lot, one
    spec-fetch-time rate), so every cycle's `profit` is that leg's native P&L
    already converted at the STATIC rate. This re-values the cycles at the
    rates the broker actually settles at, without the per-tick run_portfolio
    loop (~28x slower).

    PER DEAL (T-465). A cycle that carries `profit_deal` - every cycle an
    engine with _deal_rate_at wired produces, i.e. the fast worker path - is
    simply adopted: the engine priced each deal at its own contract while it
    realized it (tick_core._deal_rate_value): exit gross and exit commission at
    the close deal, each entry commission at its entry deal, swap per rollover
    as the static profit already had it, costs rounded after conversion. The
    old whole-cycle rescale below got three things wrong that this does not,
    measured on the EURCAD champion (4 years, static 20074.96 closed):
      - swap was converted TWICE - once per rollover inside the engine, again
        here with the gross: -112.82;
      - the cycle still open at the end of data was valued at its OPENING
        rate: +4.92 on the tail;
      - entry commission at the close rate instead of the entry deal's: +0.20.
    Adoption is idempotent (a second call adopts the same number again).

    LEGACY (cycles without profit_deal - hand-built fixtures, dicts off old
    cards, scripts/apply_fast_conversion.py): the whole-cycle rescale at the
    close-time rate, with those three errors. An OPEN legacy cycle is valued at
    `end_time` when the caller knows it (the last tick fed), else - as before -
    at its open time. bid/ask pick follows the live-MT5-verified rule
    use_ask = is_buy XOR inverse (see _prepare_conversion).

    Validated 2026-07-23 (legacy form) across the non-USD sweep jobs that did
    not truncate on a real liquidation: static gaps of 8-12% collapse to <1%
    (CHFJPY_s0 8.4%->0.3%, CADJPY_s1 -11.6%->-0.3%, GBPCHF_s0 -8.1%->-1.2%,
    AUDNZD_s0 +0.4% stays +0.4%). It does NOT capture stop-out TIMING shifts
    under the moving rate - a real-liquidation job needs the per-tick path.

    Mutates each cycle's `.profit` in place and returns the re-valued sum of
    the passed cycles.
    """
    import numpy as _np
    have_feed = conv_ticks is not None and len(conv_ticks) > 0
    if have_feed:
        ct = _np.asarray(conv_ticks["time"].values if hasattr(conv_ticks["time"], "values")
                         else conv_ticks["time"]).astype("datetime64[ns]").view("i8")
        bid = _np.asarray(conv_ticks["bid"].values if hasattr(conv_ticks["bid"], "values")
                          else conv_ticks["bid"], dtype=_np.float64)
        ask = _np.asarray(conv_ticks["ask"].values if hasattr(conv_ticks["ask"], "values")
                          else conv_ticks["ask"], dtype=_np.float64)
    total = 0.0
    for c in cycles:
        deal = getattr(c, "profit_deal", None)
        if deal is not None:
            c.profit = deal
            total += c.profit
            continue
        if not have_feed:
            total += c.profit
            continue
        if c.close_time is not None:
            t = c.close_time
        else:
            t = end_time if end_time is not None else c.open_time
        tns = _np.datetime64(t, "ns").view("i8")
        j = int(_np.searchsorted(ct, tns, side="right")) - 1
        j = max(0, min(j, len(ct) - 1))
        is_buy = c.direction == 1
        use_ask = is_buy != inverse   # XOR
        rate = ask[j] if use_ask else bid[j]
        close_upu = (native_contract / rate) if inverse else (native_contract * rate)
        c.profit *= close_upu / static_usd_per_unit
        total += c.profit
    return total


def run_portfolio(
    legs: list[PortfolioLeg],
    deposit: float = 10000.0,
    stop_out_level_percent: float | None = None,
    ledger_sweep: bool = False,
) -> list[tuple[list[GridCycleResult], list[GridCycleResult]]]:
    """Drive K legs on one shared account. Returns, in leg order,
    (short_cycles, long_cycles) per leg - the same shape as one
    run_interleaved per leg. After the run every engine carries
    stopped_out_at (the account-wide termination time or None) and, with
    ledger_sweep, ledger_withdrawn / ledger_active_balance."""
    _validate_legs(legs)

    engines: list[TickGridEngine] = []
    for leg in legs:
        leg.short_engine._prepare_run(leg.ticks)
        leg.long_engine._prepare_run(leg.ticks)
        share_prepared_arrays(leg.short_engine, leg.long_engine)
        leg._cur_idx = 0
        if stop_out_level_percent is not None:
            # T-222: a KEY, not an array. The astype("datetime64[m]") chain
            # built a full-length transient AND a full-length int64 result -
            # 16 bytes per tick of peak private memory per leg for a minute
            # number the tape's own int64 view already answers.
            leg._minutes = MinuteKeys(leg.short_engine._rt_times_ns)
        if leg.conversion is not None:
            _prepare_conversion(leg)
        engines.append(leg.short_engine)
        engines.append(leg.long_engine)

    ev_leg, ev_idx = _build_merged_events(legs)

    # --- shared-account closures (the portfolio twins of
    # _make_interleaved_account's - same formulas, summed over legs) ---
    _withdrawn = [0.0]
    _swept_realized = [0.0]

    def _sweep_tick() -> None:
        r = 0.0
        for eng in engines:
            r += eng.realized_total
        d = r - _swept_realized[0]
        if d > 0.0:
            _withdrawn[0] += d
        _swept_realized[0] = r

    def _balance() -> float:
        b = deposit - _withdrawn[0]
        for eng in engines:
            b += eng.realized_total
        return b

    def _floating_all() -> float:
        f = 0.0
        for leg in legs:
            i = leg._cur_idx
            f += leg.long_engine._floating_pnl(leg.short_engine._rt_bids[i])
            f += leg.short_engine._floating_pnl(leg.short_engine._rt_asks[i])
        return f

    def _accrued_all(t) -> float:
        a = 0.0
        for eng in engines:
            a += eng._accrued_open_costs(t)
        return a

    def _account_funds(use_balance: bool) -> float:
        bal = _balance()
        if use_balance:
            return bal
        return bal + _floating_all()

    def _leg_hedged_used_margin(leg: PortfolioLeg) -> float:
        # identical structure to run_interleaved's _hedged_used_margin,
        # but reads contract_size/margin_hedged LIVE (conversion re-marks
        # them) instead of capturing at wire-up
        se, le = leg.short_engine, leg.long_engine
        bl = blp = sl = slp = 0.0
        for o in le.orders:
            bl += o.lot
            blp += o.lot * o.open_price
        for o in se.orders:
            sl += o.lot
            slp += o.lot * o.open_price
        total = bl + sl
        if total == 0.0:
            return 0.0
        hedged = bl if bl < sl else sl
        # 2026-07-16: se/le.contract_size can now genuinely DIFFER (buy and
        # sell mark at their own bid/ask pick - see _prepare_conversion), so
        # the uncovered volume must price at whichever side actually holds
        # it, not unconditionally at se's rate (harmless before the split,
        # since the two were always kept equal in lockstep).
        big_l, big_lp, big_contract = (bl, blp, le.contract_size) if bl >= sl else (sl, slp, se.contract_size)
        used = (big_l - hedged) * (big_lp / big_l) * big_contract
        if hedged > 0.0:
            used += hedged * ((blp + slp) / total) * se.margin_hedged
        return used / se.account_leverage

    def _used_margin_all() -> float:
        m = 0.0
        for leg in legs:
            m += _leg_hedged_used_margin(leg)
        return m

    def _free_margin(engine: TickGridEngine, _time, price: float, lot: float) -> float:
        # _time (2026-07-16, added for _margin_gate_allows' new signature -
        # see tick_core.py's make_single_side_free_margin) unused on
        # purpose: time of "now" = the leg being stepped; any leg's cursor
        # works for the accrued-swap day key, use the engine's own leg
        t = engine._rt_times[_engine_leg[id(engine)]._cur_idx]
        bal = _balance() + _accrued_all(t)
        return (bal + _floating_all() - _used_margin_all()
                - lot * engine.contract_size * price / engine.account_leverage)

    _engine_leg = {}
    for leg in legs:
        _engine_leg[id(leg.short_engine)] = leg
        _engine_leg[id(leg.long_engine)] = leg
        leg.short_engine._account_funds_fn = _account_funds
        leg.long_engine._account_funds_fn = _account_funds
        leg.short_engine._free_margin_fn = _free_margin
        leg.long_engine._free_margin_fn = _free_margin

    # --- tester stop-out over the combined account (#29/#35 semantics) ---
    _stopped_out = [None]
    _prev_minute = [-1]
    _so_trace = os.environ.get("NEVOD_SO_TRACE") == "1"

    def _account_equity_now(t) -> float:
        return _balance() + _accrued_all(t) + _floating_all()

    def _leg_close_prices(leg: PortfolioLeg) -> tuple[float, float]:
        i = leg._cur_idx
        return leg.short_engine._rt_bids[i], leg.short_engine._rt_asks[i]

    _min_margin_lvl = [None]  # Ядро-5: минимум по минутным чекам

    def _stop_out_check(t) -> bool:
        """True = the account was liquidated, the whole test terminates."""
        used = _used_margin_all()
        if used <= 0.0:
            return False
        lvl = _account_equity_now(t) / used * 100.0
        if _min_margin_lvl[0] is None or lvl < _min_margin_lvl[0]:
            _min_margin_lvl[0] = lvl
        if _so_trace and lvl < 90.0:
            print(f"[so-trace] {t} level={lvl:.2f}% used={used:.2f}", flush=True)
        if lvl > stop_out_level_percent:
            return False
        combined = []
        for leg in legs:
            for o in leg.long_engine.orders:
                combined.append((leg, leg.long_engine, o))
            for o in leg.short_engine.orders:
                combined.append((leg, leg.short_engine, o))
        combined.sort(key=lambda item: item[2].open_time.astype("int64"))
        # index sweep with post-removal increment (= every second position,
        # oldest first), then the remnant closes "end of test" from the
        # tail - each order at ITS leg's last-seen market price. The
        # stop-out ALWAYS terminates the test (#35).
        idx = 0
        while idx < len(combined):
            leg, eng, o = combined.pop(idx)
            bid, ask = _leg_close_prices(leg)
            eng._force_close_order(o, t, bid if eng.is_buy else ask, reason="stop_out")
            idx += 1
        for leg, eng, o in reversed(combined):
            bid, ask = _leg_close_prices(leg)
            eng._force_close_order(o, t, bid if eng.is_buy else ask, reason="end_of_test")
        for leg in legs:
            for eng in (leg.short_engine, leg.long_engine):
                # liquidation cancels pendings too; without this a side
                # with a live gap/fuse ladder lost its dying cycle RECORD
                # (money stayed correct) - same fix as the interleaved
                # account's _stop_out_check (2026-07-11)
                if not eng.orders and (eng.pending_stops or eng._fuse_closed_count > 0
                                       or eng._fuse_realized != 0.0):
                    eng._close_remnant_cycle(t, reason="stop_out")
        _stopped_out[0] = t
        return True

    # --- per-leg account guards (one EA instance per chart) ---
    guard_state = [(_LegGuardState(leg) if leg.account_guards is not None else None) for leg in legs]
    for leg in legs:
        if leg.account_guards is not None:
            leg.short_engine._no1order_by_drawdown_percent = leg.account_guards.no1order_by_drawdown_percent
            leg.long_engine._no1order_by_drawdown_percent = leg.account_guards.no1order_by_drawdown_percent

    def _stop_trade_active(g: AccountGuards, st: _LegGuardState,
                           dd_percent: float, dd_currency: float) -> bool:
        pct_on = False
        if g.stop_trade_by_drawdown_percent > 0:
            if st.st_pct_latched:
                pct_on = dd_percent >= g.stop_trade_by_drawdown_percent_off
                if not pct_on:
                    st.st_pct_latched = False
            else:
                pct_on = dd_percent >= g.stop_trade_by_drawdown_percent
                if pct_on and g.stop_trade_by_drawdown_percent_off != 0:
                    st.st_pct_latched = True
        money_on = False
        if g.stop_trade_by_drawdown_money > 0:
            if st.st_money_latched:
                money_on = dd_currency >= g.stop_trade_by_drawdown_money_off
                if not money_on:
                    st.st_money_latched = False
            else:
                money_on = dd_currency >= g.stop_trade_by_drawdown_money
                if money_on and g.stop_trade_by_drawdown_money_off != 0:
                    st.st_money_latched = True
        return pct_on or money_on

    def _guard_block(k: int, i: int) -> int:
        """The EA's account-level tick_handler block for leg k's instance:
        its OWN floating, the SHARED balance. Returns a _PRELUDE_* code."""
        leg = legs[k]
        g = leg.account_guards
        st = guard_state[k]
        se, le = leg.short_engine, leg.long_engine
        t = se._rt_times[i]
        bid = se._rt_bids[i]
        ask = se._rt_asks[i]
        # profit_clear, not pips-only: the EA guard drawdown is
        # -profit_clear_currency() = -(price + commission + swap) (order.mqh:99,
        # layer_account.mqh:61). Mark the OPEN positions' accrued swap +
        # commission, matching tick_prelude and _account_equity_now's stop-out
        # mark (core #108 UPDATE 31/32). Cached per (basket_ver, day).
        # price part scaled by the day's contemporaneous-over-static
        # conversion ratio (core #108 UPDATE 36), same _conv_day_factor as
        # tick_prelude/_GuardWalk - keyed on the calendar day so all three
        # evaluators read the identical factor. accrued stays unscaled (its
        # swap is already rate_at-priced; commission static on every path).
        fl_long = (le._floating_pnl(bid) * le._conv_day_factor(t)
                   + le._accrued_open_costs(t))
        fl_short = (se._floating_pnl(ask) * se._conv_day_factor(t)
                    + se._accrued_open_costs(t))
        floating = fl_long + fl_short
        balance = _balance()
        dd_currency = -floating
        profit_percent = floating / (balance / 100.0)
        dd_percent = -profit_percent
        se._account_dd_percent = dd_percent
        le._account_dd_percent = dd_percent
        se._block_work_by_stop_trade = False
        le._block_work_by_stop_trade = False

        close_by_profit = ((g.close_all_by_profit_percent > 0
                            and profit_percent >= g.close_all_by_profit_percent)
                           or (g.close_all_by_profit_money > 0
                               and floating >= g.close_all_by_profit_money))
        close_by_dd = ((g.close_all_by_drawdown_percent > 0
                        and dd_percent >= g.close_all_by_drawdown_percent)
                       or (g.close_all_by_drawdown_money > 0
                           and dd_currency >= g.close_all_by_drawdown_money))

        if (close_by_profit or close_by_dd) and le._trade_session_closed(t):
            # T-345: a guard close is a market order like any other - the
            # venue refuses it inside the symbol's trade break. Mirrors
            # tick_core.tick_prelude's branch verbatim: the condition is
            # re-evaluated every tick, so the guard fires on the first
            # in-session tick instead of at a price that was never
            # tradable, and both sides of the leg share one symbol, hence
            # one check. Not an early return - the chain falls through to
            # _PRELUDE_STEP, exactly as the single-symbol driver does.
            le._deny("guard_market_closed")
            se._deny("guard_market_closed")
        elif close_by_profit or close_by_dd:
            for eng, px in ((se, ask), (le, bid)):
                if eng.orders:
                    eng.cycles.append(eng._close_all(t, px, reason="guard_close_all"))
                    eng._record_margin(t)
                elif eng.pending_stops:
                    eng.pending_stops = []
                    eng._close_remnant_cycle(t, reason="guard_close_all")
                if close_by_dd and g.close_all_by_drawdown_stop_trade:
                    eng._is_block_work = True
            return _PRELUDE_SKIP
        elif (g.bite_by_drawdown_percent > 0 and g.bite_interval_sec > 0
                and dd_percent >= g.bite_by_drawdown_percent):
            worse_is_long = fl_short > fl_long
            worse = le if worse_is_long else se
            last = st.bite_last_long if worse_is_long else st.bite_last_short
            elapsed = (t - last) / np.timedelta64(1, "s")
            if worse.orders and elapsed >= g.bite_interval_sec:
                px = bid if worse.is_buy else ask
                if worse.bite_worst_order(t, px) is not None:
                    if worse_is_long:
                        st.bite_last_long = t
                    else:
                        st.bite_last_short = t
        elif _stop_trade_active(g, st, dd_percent, dd_currency):
            worse = le if fl_short > fl_long else se
            worse._block_work_by_stop_trade = True
        return _PRELUDE_STEP

    # --- the merged event loop ---
    n_events = len(ev_leg)
    e = 0
    while e < n_events:
        k = ev_leg[e]
        i = int(ev_idx[e])
        leg = legs[k]
        leg._cur_idx = i
        if leg._conv_idx is not None:
            _apply_conversion(leg, i)
        if ledger_sweep:
            _sweep_tick()
        if stop_out_level_percent is not None:
            minute = leg._minutes.minute(i)
            if minute != _prev_minute[0]:
                _prev_minute[0] = minute
                if _stop_out_check(leg.short_engine._rt_times[i]):
                    break
        if leg.account_guards is not None:
            if _guard_block(k, i) == _PRELUDE_SKIP:
                e += 1
                continue

        nxt = leg.short_engine._step_tick(i)
        if nxt != i + 1:
            raise RuntimeError(f"leg {leg.symbol} short side stepped {i}->{nxt}: lockstep broken")
        nxt = leg.long_engine._step_tick(i)
        if nxt != i + 1:
            raise RuntimeError(f"leg {leg.symbol} long side stepped {i}->{nxt}: lockstep broken")
        e += 1

    # --- finish ---
    if ledger_sweep:
        _sweep_tick()
    for eng in engines:
        eng.stopped_out_at = _stopped_out[0]
        eng.min_margin_level_percent = _min_margin_lvl[0]
        if ledger_sweep:
            eng.ledger_withdrawn = _withdrawn[0]
            eng.ledger_active_balance = _balance()

    return [(leg.short_engine._finish_run(), leg.long_engine._finish_run()) for leg in legs]
