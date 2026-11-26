# Feature parity: the original EA (MQL5) vs the Python engine

Compiled 2026-07-07 from the source audit (logic/, framework/ against
python_bridge/engine/) after the divergence investigations. Update on
any engine change that affects parity.

Legend: ✅ implemented equivalently · ≈ implemented with a documented
approximation · ⛔ NOT implemented · ➖ not applicable in the
tester/lab. "Default" = whether the feature is active under the EA's
shipped settings + our lab overrides (the blob in
optimize_supervisor_config.py).

## 1. Grid core (trading math)

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| Grid step tiers (GridStep/Level/2/3/AddPips/GridStop) | calc_grid_step.mqh | tiers.grid_step_pips | ✅ | the check order is preserved literally |
| Lot multiplier tiers (Mult/MultStart/Level2/3/Corr/Mult4) | calc_lot.mqh::get_factor | lot_tiers.lot_factor | ✅ | |
| Lot compounding off the last order (CalcLotType=last_order) | calc_lot::get_by_last_order | lot_tiers.cumulative_lot_multiplier | ✅ | the min_order mode exists too |
| mult_stop = TIER-CORRECTION growth freeze (NOT depth, NOT a stop of the lot compounding) | calc_lot/get_factor | lot_tiers | ✅ | semantics checked in the 07.07 investigation; **wording corrected 24.10.2026 (T-616.3, core-digger reading, docs/reports/T616_mult_stop_gap_lot.txt section 1; the old words 'multiplier growth freeze' read as if the lot stopped growing)**: mult_stop clamps ONE argument, the level fed to get_factor (calc_lot.mqh:35-38, the only use of mult_stop in logic/; port lot_tiers.py:77-78). Past the stop the level2 / level3 / mult4 CORRECTIONS stop growing, but the factor f(stop) still multiplies in at every further knee (default mult_type last_order: calc_lot.mqh:150-156 loops `result *= get_factor(i + 1)` for i = 1..lvl-1), so the lot itself keeps compounding; the max_lot cap (calc_lot.mqh:212-218) hides the difference once it binds. It never touches the grid step (that is grid_stop: calc_grid_step.mqh:29-31, tiers.py:22-23) and never stops a level from opening (max_open_orders does). On the ADAPTIVE route the factor that f is built on is rewritten every H1 row (policy.py:80-84,121); on the static route it is the config value (config.py:1893) |
| max_lot cap = coefficient × base lot | calc_lot::get | tick_core._lot_for_level | ✅ for knees >= 2; **⚠ UNVERIFIED (T-600 E6) for knee 1** | UNVERIFIED (T-600 E6, 18.10.2026), read from the sources by the core-digger (docs/reports/T599_lens_engine_round2.txt, B6): the EA caps knee 1 too (calc_lot.mqh:212-218), the engine returns `_base_lot()` for lvl 1 BEFORE the cap and caps knees >= 2 only (tick_core.py `_lot_for_level`; scripts/t363_geometry.py mirrors it). Equal for every cap >= 1 (the cap is max_lot x base, so knee 1 = base never exceeds it); differs for a cap below 1, which validate() allows (0 = uncapped, any value > 0). No champion and no live bot carries a cap below 1. Not run, not compared with a real MT5 log. Owner of the verification: T-600. |
| Lot rounding NormalizeDouble(lot, lot_exp=2) | logic_handler open_lvl_handler | tick_core._normalize_lot | **✅ (implemented 07.07)** | half-away-from-zero rounding as in MQL (not Python's banker's round()); ONCE off the compounded value, not chained off rounded ones; the max_lot cap BEFORE rounding — all as calc_lot::get; tests/test_lot_normalization.py |
| TP tiers (TakeProffit/Level1/Corr/Level1_5/Level2FixPips) | calc_take_profit::get_pips | tiers.tp_pips | ✅ | naming: MQL Level1_5 = python level2 |
| TP types: tp_avg / tp_level_without_loss | calc_take_profit::get_type | tiers.tp_type_for + take_profit.py | ✅ | the tp_level_without_loss default fixed 06.07 |
| Swap/commission in the no-loss line (tool_take_profit.mqh:59 `commission + swap`) | kernel_order::commission()/swap() | basket_tp_price: cost per BasketEntry (the ENTRY leg's commission), swap excluded | ✅ | the MQL5 kernel for an OPEN position sums DEAL_SWAP/DEAL_COMMISSION over deals: the entry deal's DEAL_SWAP = 0 (swap sits in POSITION_SWAP until close) → swap NEVER enters the line (confirmed by dda15b8f: a TP after weeks = exactly wavg−39p; an MT4 build's OrderSwap() would return live swap — a real MT4/MT5 divergence at the author's). The entry-leg COMMISSION DOES enter: the demo tester charges 0.001%/deal — PROVEN 08.07 by solving three independent real TPs of 3c0fb03d (each exactly Σcommissions/lots ≈1p above the clean wavg; tests/test_take_profit_costs.py reproduces bit-exact) |
| Auto-switch to no-loss past TakeProffit_Level2 (lvl3) | get_type is_lvl3 | tiers.tp_type_for | ✅ | |
| ct timer (TakeProffitControlTiming=90s, no-loss override) | logic_handler is_ct_elapsed | tick_core._maybe_apply_ct_timer | ⚠️ UNVERIFIED (T-338) | UNVERIFIED 20.09 (T-338): the branch is ported, but its GATE differs - tick_core.py:1100 returns early on tp_type_for(...) == "tp_level_without_loss" while the EA gates on !is_lvl3, and on this corpus the base tp type equals that string everywhere, so the cost check (profit_on_tp < 0) never executes on our side. Also _profit_at_price (tick_core.py:1011-1015) sums the price part only. Consequence measured by reading, not by a run: costs CANCEL in the no-loss line, so carry can never fire the hook; it fires only at negative take_proffit_level1_corr, and then the EA moves the target FURTHER (breakeven + noloss_fixpips) - a real basket of that shape lives LONGER than ours. _is_first_tick ported 08.07: the bot's very first ct check of its life (once per run) fires immediately, without waiting out the timer |
| Max orders (MaxOpenOrders=15) — the real depth cap | is_can_add_order | tick_core/max_open_orders | ✅ | |
| MinTimeStep between adds | is_min_time_step_valid | gating.is_min_time_step_valid | ✅ | default 0 (off) |
| **Add anchor: the order an add's distance is measured from** | logic_handler.mqh:128 (the assignment `_last_order = layer_order::get_max`, the deepest order by PRICE) and the uses at :171 and :181; framework/layer/layer_order/layer_order.mqh ~93-105 | tick_core `_deepest_price` (`orders[-1].open_price`, the highest-lvl LAST-APPENDED order), tick_core_fast.py:907, tick_core_fast_interleaved.py:329 | **⚠ UNVERIFIED (T-600 E5)** | UNVERIFIED (T-600 E5, 18.10.2026), from reading the sources, not run: the two anchors coincide while every new fill is at least as deep as all earlier fills, which holds for every positive step at an ordinary market fill (a fill at a retraced price - a non-zero delay or a gap ladder - can part them too, not examined); with a step <= 0 (a negative Level2/Level3 add-pips can drive the effective step through zero) a later fill can sit shallower than an earlier one and the EA and the clone would measure the next add from different orders. No champion and no live bot has a step <= 0, and no lab arm has built one. Owner of the verification: T-600. |

## 2. Cycle entry (the first order)

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| Candle filter (CandlesToOpen1Order=3, MinPips, MaxPips, Revers, TF=M1) | can_open_first_order + skip_candles | candle.py + tick_core._candle_filter_allows, bars via addon_grids.resolve_filter_bars | ✅ | woven in 07.07; **OFF by default in both worlds** (user decision; the blob sends CandlesToOpen1Order=0). The cause of the f0dca765 sign flip. **SOURCE fixed 2026-07-22 (core #108):** the bars are MT5's OWN M1 series (higher filter timeframes derived from it, bit-exactly), not a rebuild from our tick copy - see §3.3 for why that is not the same data and what the difference cost. **UNVERIFIED for TF >= H1 (T-501, 30.09.2026): the EA's get_seconds_from_time_frame() returns time_frame*60 (framework/common/time.mqh:7, used at logic_handler.mqh:1108), so PERIOD_H1 = 16385 sleeps 983100 s, while the port sleeps one real bar (tick_core.py:1331); every real-MT5 comparison used TF=M1; latent while candles_for_open_first_order=0 (all 22 champions, off by default)** |
| Weekly trade window (TradeStartDay..EndDay) | scheduler pre_check_trade_on_week | gating.is_within_weekly_trade_window | ✅ | the Sun00:00–Sat12:00 default is active |
| FinalGridDate — first orders only | is_can_open_first_order | gating.is_within_final_grid_date | ✅ | the grace-period mechanic's foundation |
| PauseOnClose after a cycle close | is_wait_stop_on_close | gating.is_close_pause_elapsed | ✅ | default 0 ; **UNIT FIXED 18.10.2026 (T-600 E1): the EA input is MINUTES (defines.mqh:849, `pause_on_close_in_sec = 60 * bs(PauseOnClose)`), the engine field is SECONDS; set_converter.convert multiplies by 60 and config.per_side_tester_inputs divides (and refuses a pause that is not whole minutes). Until then a community set's PauseOnClose=15 paused the clone 15 s instead of 15 min (19 of the 2708 .set files of the repository carry a nonzero value, 18 of them in the community library sets_tlap_2738; no champion and no live bot does). The pauses of those sets are LIVE now, so the numbers of any pilot or community run of them move, and the history-clock semantics (which close time the EA measures from) stay the T-501 row below** ; **UNVERIFIED (T-501, 30.09.2026): the EA asks the newest HISTORY ORDER of the side's type and takes ORDER_TIME_DONE (layer_order.mqh:227-244, kernel_order.mqh:467-468); the closing order of a BUY position is a SELL, so the EA's clock may not be the port's 'cycle close of its own side' (gating.py:95-103); no runtime check exists (no tester channel); latent while pause_on_close=0 (all champions, not in the search space)** |
| MinLeverage | is_leverage_valid | gating.is_leverage_valid | ✅ | default 0 |
| NewPositionPause 1–10 / TradePause / IntraDay 1–10 / IntraDayStopTrade / CloseAllOrders_EveryDay | scheduler.mqh | gating.py (as lists) | ✅ for the list plumbing; **⚠ three divergences UNVERIFIED, one row each below (T-336, T-339, T-349, 04.10.2026)** | all empty/off by default on every card (T-427 census: docs/reports/T427_knob_census.txt) |
| **WARNING UNVERIFIED (T-336): CloseAllOrders_EveryDay - THE EA CLOSES IN A THREE-MINUTE WINDOW WITH A LOCK, THE PORT ON THE FIRST CROSSING TICK** | scheduler.mqh:289-290 (`total_minute = 60 * hour + minute`, a window of three minutes, locked for the rest of the day) | gating.should_force_close_daily (gating.py:187-203: `prev_minutes < target_minutes <= minutes`, one tick) | **⚠ UNVERIFIED (T-336, found 17.09.2026 by reading the sources, declared 04.10.2026)** | The port closes on the single tick that crosses the daily moment; the EA keeps a three-minute window open and locks it, and the config comment of `close_all_orders_daily_minute` called the field a duration while the source reads it as a time of day. NO CARD USES IT: `close_all_orders_daily_hour` and `_minute` are 0 on all 169 033 cards of 824 catalogs (T-427), so no published number has seen the difference. Not ported and not checked against a real MT5 log: a config that turns the field on must first fix this row (port the window with the side lock, a test red on the one-tick form). |
| **WARNING UNVERIFIED (T-339): THE WINDOW FAMILY (IntraDay*, the weekly trade window) - THE BOUNDARY IS INCLUSIVE IN THE PORT AND HALF-OPEN IN THE EA, A DEGENERATE SLOT, NO SWITCH** | scheduler.mqh:630 (`start <= value && value < end`, the end is EXCLUDED; one helper serves IntraDay, IntraDayStopTrade and CloseAllOrders) | gating.py:135, 150, 184 (`start <= t <= end`, the end is INCLUDED) | **⚠ UNVERIFIED (T-339, found 17.09.2026, declared 04.10.2026)** | The window edge differs by one minute, in both directions at once; a slot with start equal to end behaves differently; the port has no switch for the family. NO CARD USES IT: every `intraday_first_order_window*` is 0 on all cards and the weekly window is one default (Sunday 00:00 - Saturday 12:00, no restriction) (T-427). Not ported: a config that sets a window must first fix this row (exclusive end, a test red on the inclusive compare, all-degenerate slots trade round the clock). |
| **WARNING UNVERIFIED (T-349): THE BITE CLOSE (bite_worst_order) HAS NO TRADE-BREAK GATE IN EITHER DRIVER** | the EA closes by market, which the venue refuses in a trade break (the T-82 and T-345 class: a close refused at 01:00 lands at 01:05) | `TickGridEngine.bite_worst_order` called from tick_core.py:4769 and from portfolio.py:816, neither behind `_trade_session_closed` | **⚠ UNVERIFIED (T-349, found 18.09.2026 while closing T-345, declared 04.10.2026)** | The guard close got its trade-break gate in both drivers (T-345); the bite close is the next member of the duplicated-evaluator family and is still ungated in BOTH drivers (the lesson of the T-345 row: a checkmark over a driver nobody read). NO CARD USES IT: `guard_bite_by_drawdown_percent` is 0 on all 169 033 cards (T-427). Not fixed: a config that sets it must first gate both callers (a test per driver red on the current code: the bite fires in a closed hour and must move to the first tradable tick). |
| No1Order_ByDrawdownPercent (first-order block on account drawdown) | is_drawdown_percent_block | AccountGuards.no1order_by_drawdown_percent (run_interleaved) | **✅ (09.07, #7; interleaved only)** | block = dd% > threshold at every tick. FINDING: the EA's _Off input has NO functional effect — the _drawdown_percent_block latch is written/logged, but no gate ever reads it (logic_handler.mqh:869-886) |
| MaxTradePairs / CurrencyBlock (multi-pair blocks) | is_max_pair_block/is_currency_block | — | ⛔➖ | portfolio-level, default 0; meaningless in a single-pair simulation |
| CurrencyForMinLot (balance-scaled base lot; = CurrencyFor001Lot in newer versions) | calc_lot_by_balance + get_base_lot | tick_core._base_lot (interleaved only — needs the shared balance) | **✅ (09.07, #8)** | lot = truncate(lots×funds/threshold, lot_exp) floored at market_lot_min; recomputed at knee 1 of EVERY cycle, within a cycle the base = knee 1's lot (_cycle_base_lot; the max_lot cap × that base). All 20 vectors of the EA's own unit test reproduced. Plus the v1.54 MM block: NotUsedCurrency (ex-NotUsedBalance), UseBalanceForMM (false = off equity), UsedCurrencyPercent — funds=(balance|equity−NUC)×UCP/100; defaults = exactly v1.43. A sequential run with a nonzero threshold fails loudly |

## 3. In-the-moment filters (spread/volatility)

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| MaxSpread + the MaxSpreadStopTradingTimining cooldown | is_spred_valid | tick_core._is_spread_valid | ✅≈ | spread as WHOLE points (rint), like SymbolInfoInteger(SPREAD) — 08.07. **UNITS (09.07, the a49bc09e post-mortem):** the EA pre-multiplies MaxSpread ×bit_multiplier at parse (defines.mqh:844) — input 50 = a threshold of 500 POINTS; the port compared against the raw 50 (10× stricter) — fixed (×_bit_mult) |
| VolCandleMaxSize (M1) + the VolStopTradeTimining cooldown | is_vol_valid | tick_core._is_vol_valid + fills.compute_running_bar_range_pips | ✅≈ | the CURRENTLY-forming candle's height from ticks. **Floating-point boundary bug fixed 2026-07-18 (task #105/#3):** an exact-multiple-of-a-point candle range (e.g. 20 points/2.0 pips) could compute as 2.000000000001023 via raw `(high-low)/pip_size`, flipping `> vol_candle_max_size` to True where the real EA's INTEGER-points comparison (`tool_candle::get_candle_size_by_high_low_p` returns an `int`) correctly passes - found on real GBPJPY tick data, cost ~4 minutes of extra cooldown and cascaded into a missed add-level hours later. `compute_running_bar_range_pips(..., point_size=)` now rounds to the nearest whole point first, matching `_is_spread_valid`'s already-fixed `spread_points = np.rint(...)` treatment exactly. **Same-class completion 2026-07-22 (core #108):** the truncated points were scaled back to pips as `points × point_size / pip_size`, a roundtrip that lands one ulp ABOVE the true value at some exact touches (110 points → 11.000000000000002, tripping VolCandleMaxSize=11 where the EA's integer `110 > 110` does not); now scaled by the integer points-per-pip, exact wherever the comparison can flip. The still-≈ caveat below (GLOBAL cooldown timers) is unrelated and remains open |
| **The ≈ caveat: the cooldown timers are GLOBAL across both sides** | logic_handler.mqh:7-8 (file-scope) | sequential mode: per-side; **run_interleaved (09.07): a SHARED GateTimers, EA-exact** | ✅ (interleaved) / ≈ (sequential) | 09.07: the slow core got run_interleaved(short,long) — both sides step one tick (short first, entry_point.mqh:363/369) with ONE timer object; arming/clearing exactly at the moments the sides really evaluate. Requires delay 0/0; campaigns (delay>0) stay on the sequential mode with the per-side approximation. NB the negative experiment of 09.07 — interleaving by itself did NOT move knee 7 of a49bc09e (the root was the MaxSpread units, §4); the interleaving's value is the foundation for account features (#7) and the exact timer model going forward |

**Which of these arrays the two sides may SHARE (07.09.2026, T-223).**
`share_prepared_arrays()` drops one of the pair's duplicate derived arrays to
save ~3GB on 100M+ tick windows, and its sharing condition for
`spread_points` used to be equal `point_size` alone - true only while the
spread pad/force pipeline is off. `spread_pad_pips` and `force_max_spread`
are PER-SIDE settings, and `_prepare_run` recomputes `spread_points` from the
PADDED bid/ask arrays whenever either is set, so a pair padded differently
had the long side reading the SHORT side's spread out of `_is_spread_valid`,
every add trigger and every pending-bracket refresh - a spread that was never
quoted to it. The condition now also requires the two sides' pad/force
pipelines to be identical (the key is recorded inside `_prepare_run` from the
values actually handed to `spread_prep.prepare_spread_arrays`, not re-read
from `self.settings` afterwards, which a schedule row may already have
replaced); otherwise each side keeps its own array. Pad 0 + force off on both
sides - the champions and the determinism reference path - collapses to one
key and still shares the same object, so nothing anchored moved (the gate
re-run on this change: 677.83 / 505.31 / 1.3414 / 183, byte-identical).
`bar_range_pips` next to it was already guarded this way. Pinned by
`tests/test_t223_spread_points_per_side.py`; 8 of its 12 tests fail on the
old condition.

## 3.0.1 THE 2026-07-19 REVISION: "tick-stream noise" REFUTED, the real
## mechanisms were deterministic engine bugs (task #105)

A dedicated Model=4 Tester probe (flea_probe.mq5 + scripts/
dispatch_flea_probe.py) dumped EVERY OnTick tick and every closed M1 bar
the Tester fed the EA for the whole GBPJPY Jan-2025 verification month.
Result: the Tester's tick stream is bit-identical to this project's cached
`copy_ticks_range` download (4,073,694 common ticks, 14 extra on the
Tester side over a month, 0 missing) and the closed M1 bars match
tick-reconstructed bars 30,859/30,859 with ZERO candle-type flips. The
prior session's conclusion that SELL 01-08/01-10/01-13's reopen-timing
gaps were "unavoidable tick-composition noise on a rarely-satisfied vol
threshold" is therefore WRONG - the data was never different; the engine's
own timer arithmetic was (see §3.2). Corollary worth keeping: real's
bar-boundary opens (15:18:00.000 etc.) happen because the vol gate's
forming-bar range is ~0 on the FIRST tick of a fresh M1 bar - the gate is
trivially satisfiable at bar opens, so what actually decides an open is
WHICH tick the 120s pause-expiry/strong-sleep chain releases on, a fully
deterministic function of timer phase - not of rare "calm minutes".

After the §3.2/§2 fixes, scripts/flea_cycle_diff.py (run_interleaved +
shared GateTimers + account_guards) matches the saved real dispatch on
ALL 9 cycles of the month - opens, closes AND level counts to the second
(incl. the formerly-"chaos" BUY 01-02 7/7 and SELL 01-16 22/22). The
residual +3.52% money gap is entirely §8.1's static profit-currency
conversion (quantified there).

## 3.1 Bitwise price arithmetic (2026-07-08)

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| Pips→price as int points × Point() | defines.mqh (×bit_multiplier at parse) + layer_market::to_points | tick_core._pips_to_price (step, gap_min, TP offsets, the fuse's 1-pip topping) | ✅ | pips×pip_size is 1 ulp BELOW the EA's (int×10)×Point on ~20% of values — flipped >= on exact touches |
| Add trigger: DISTANCE >= step (subtraction) | is_can_add_order → get_distance | both engines; the fast mask is distance-based (the anchor+step threshold removed) | ✅ | the addition rounding path ≠ subtraction: dda15b8f knee 11 (the real pass skipped the 1.11380 touch because 1.11380−1.11110=0.0026999…) |

## 3.2 EA whole-second timer semantics (2026-07-19, task #105)

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| timer_t arithmetic is INTEGER SECONDS | framework/common/timer.mqh (`_start = TimeCurrent()`, `is_elapsed()` = `(int)(now-start) >= interval`) | tick_core._ea_deadline() (spread/vol), _maybe_apply_ct_timer (int-sec compare), fast/interleaved searchsorted anchors truncated | ✅ | MQL datetimes truncate milliseconds: a 120s pause armed on a tick at 15:15:38.743 ends at 15:17:38.000 SHARP - a tick at 15:17:38.050 already re-checks. The old ms-anchored deadlines released up to 999ms late, and because re-arms happen at re-check moments the error compounds along a pause chain - it decides which side of an M1 bar open an expiry lands on, i.e. whether the vol gate sees a ~0-range fresh bar (passes) or a formed bar (fails). Fixed everywhere a deadline is armed or compared |
| is_min_time_step_valid strict int compare | logic_handler.mqh:990 (`step < (int)(now-open)`) | gating.is_min_time_step_valid | ✅ | strict >, whole seconds |
| is_wait_stop_on_close NON-strict int compare | logic_handler.mqh:1081 (`pause <= (int)(now-close)`) | gating.is_close_pause_elapsed | ✅ | proceed at EXACTLY pause seconds; ms truncated. NB in MQL this check also arms the SHARED _strong_sleep_timer with the remaining pause (1085-1088) - python models the pause separately from the candle-filter sleep; equivalent while the two mechanisms don't overlap (a filter failure short-circuits before the pause check ever arms), kept as a documented modeling difference |
| First-order gate EVALUATION ORDER | is_can_open_first_order + is_can_open_order tail | tick_core._can_open_first_order | ✅ | exact MQL order restored: ... !strong_sleep && trade times && candle filter && !wait_stop_on_close && !dd_block && leverage && final_date, THEN !stop_trade_time && spread && vol. The old order ran the dd-block/stop_trade checks BEFORE the candle filter, suppressing skip_candles() sleep-arming at moments the real EA arms it (and vice versa for the cooldown timers at the tail) - another timer-phase divergence source |
| Candle merged-size as truncating (int) points | tool_candle::get_merged_candle_size_* via to_pips | candle._to_ea_points + the gate compares POINTS (2026-07-22) | ✅ | closes the 1-point-wide band above CandlesToOpen1Order_MaxPips that the EA passes (250.7 pts → 250, not > 250) and raw floats failed, plus ulp-below-integer boundaries (same class as the vol-candle fix). **COMPLETED 2026-07-22 (core #108):** truncating at point granularity was only half the port - the result was then divided back into PIPS and compared as a float, which re-inflates an exact touch by one ulp (260 points → 26.000000000000004 > MaxPips=26, where MQL's own `260 > 260` passes). logic_handler.mqh:1151/1158 compares two INTEGERS, and so does the port now (thresholds scaled ×bit_multiplier, like the EA's own parse). Cost of the ulp before the fix: GBPAUD_s3's entire year-long gap - one rejected bar, one never-opened 12-level basket, $1179 |

## 3.3 WHERE OUR DATA IS NOT BIT-EXACT: the tick copy, and what it cost
## (core #108, 2026-07-22)

**The Tester builds its bars from the ticks it replays** - probe-verified,
not assumed: bar close == last tick bid of its own stream, 1428/1428
bit-identical over a day, with the same 50 minutes not-decimal-clean on both
sides ("1429 bars generated" in the journal is literal).

**But our copy of those ticks is not bit-identical to its.** Over the probe
day (AUDNZD 2024-07-01) our cache and the Tester's stream disagree on 1,684
of 62,405 bids (2.7%) and 2,260 of 62,405 asks - always by exactly one ulp,
always with ours being the clean decimal value and the Tester's the noisy
one. The two MT5 doors differ: `copy_ticks_range` (the python API our cache
is built from) hands out CLEANED doubles - 0 of 2,000,000 sampled bids is
anything but the nearest double of its own 5-decimal value - while
`copy_rates_range` preserves the noise (15.71% of M1 bar fields over a
GBPAUD year). We do not round anywhere; the cleaning happens on MT5's side of
the tick API.

Two consequences, and they are NOT symmetric:

| where | status | why |
|---|---|---|
| first-order candle filter | **CLOSED 2026-07-22** - the filter now reads MT5's own M1 series (`addon_grids.resolve_filter_bars`), never a tick rebuild | the EA turns a price DIFFERENCE into INTEGER POINTS (`to_pips`, a truncating cast) and compares integers, so one ulp becomes a whole point at an exact boundary. Measured: AUDNZD_s4's entire year-long divergence was one such flip (39 vs 40 against MinPips=40), and of GBPAUD_s3's 476 scorable EA rejections, rate-sourced bars match 462 with ZERO off-by-one against 376/86 for tick-rebuilt ones |
| execution path (fills, distances, TP levels) | **UNVERIFIED, documented, not fixed** (real-MT5 check blocked by the tester rebuild, T-243) | the same ulp is present in the prices the engine fills at, but nothing there truncates a difference to integer points - fills compare a price against a computed level, where an ulp changes an outcome only if the two are equal to the last bit. **AN INSTANCE WAS OBSERVED 24.09.2026 (T-448) and it is not microscopic**: on AUDCHF a spread pad of 0.000000001 pip - a shift of 5e-14 in price, a millionth of a cent over four years - moves the four-year result from 7147.13 income / 5829.37 floor to 2403.19 / 25030.81, and the effect SATURATES: pads from 1e-9 to 5e-4 all land in the band 2392..2403. The zero pad is the special case, because tick_core.py:3419 skips the whole pad pipeline at exactly zero. Whether the cause is grid alignment (any positive pad takes every bid down and every ask up off the point grid, one-directionally) or genuine chaos at that scale is the open half of T-448. GBPJPY still matches real MT5 cycle-for-cycle to the second. Recorded here rather than waved off, per CLAUDE.md's no-unverified-assumption rule |

The vol gate is unaffected either way: it reads the FORMING bar (shift 0),
which has no rate-series equivalent and whose tick reconstruction was proven
exact against a live MQL probe (candle_probe.mq5, 1951/1951 rows, §3.0.1).

Cost of the bar source, measured before adopting it: M1 fetch 0.1-0.4s per
symbol-year, 5.9 MB against 356 MB of ticks for the same window (+1.7%), M5
derived from M1 bit-identical to MT5's own M5 (75,281/75,281 bars, all four
fields) so ONE cached series serves every filter timeframe, and all 20 sweep
symbols have M1 bar counts exactly equal to their tick-minute counts (zero
bars without ticks, zero minutes without a bar). The run gets FASTER: reading
M1 and deriving costs 0.04-0.08s where rebuilding from 38.6M ticks cost
1.09-1.20s.

TOOLING NOTE, earned twice: `pd.read_csv`'s default float parser is not
correctly rounded and lands ±1 ulp off - it silently "cleaned" the probe's
own dump and produced a confident, wrong conclusion. Any bit-level analysis
of a probe CSV must pass `float_precision="round_trip"`.

## 4. Gaps and pending orders

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| Gap detection (GapMinPips/GapMinPercent) | calc_gap::is_gap | tick_core._is_gap | **✅ (2026-07-08)** | the exact formula; a regular level cross without is_gap = ONE market order per tick at the market price (like the EA) |
| **op_stop: pendings as market OBJECTS** (the ladder up to adjusted_price with a whole-ladder shift, the GapMaxStopOrders cap, regeneration as the gap deepens, execution by touch/at the tick's price when jumped past, process_order_stop_aligment re-anchoring after every fill, removal at cycle close and at orders==0) | logic_handler op_stop case | tick_core: PendingStop + _build_gap_ladder/_process_pending_fills/_align_pending_stops/_pending_mode_step | **⚠ REGENERATION IS WRONG (2026-08-16, T-069/T-017; fix is T-084)** — the rest ✅ (2026-07-08, task #19) | The old note said "both engines run a SHARED per-tick step in pending mode — identity by construction". That sentence is about the two PYTHON engines agreeing with each other, and it was silently read as agreement with the EA. It is not. **`_build_gap_ladder` replaces `self.pending_stops` WHOLESALE, so a still-live rung from an earlier gap disappears; in the EA that rung is a real ticket and it stays.** Proven on the storm window (XAUUSD 2026-01-01..2026-01-20, config 73730c78) event for event: both gaps agree to the cent including the minimum distance from market (4355.10 -> 4358.78 at step 3.02/0.54; 4401.30 -> 4411.83 at step 4.22/0.70), both number the new rung 15, and at 03:04:07 the tester holds **two** pendings at once (#168 sell stop 0.02 at 4358.26 and #355 sell stop 0.08 at 4411.13) while python holds only the new one. #168 lives to `order canceled due end of test`. Two consequences, one defect: the freed slot lets python open a knee the EA does not (its hanging basket carries a HOLE at lvl 2 and a top at **lvl 16 with max_open_orders=15**, worth -5 124.91 = 99% of that window's -8.16% gap), and rungs the EA kept were sometimes filled later, which matches the SIGN of the aggregate 5946 opens against python's 5872 - direction only, never measured; the counters must converge after the fix, and if they do not, a second effect lives next to this one. Related: in the EA `lvl` is a RANK BY PRICE re-issued every re-sort (`framework/layer/layer_order/layer_order.mqh`, `get()` sorts by open_price and sets `item.lvl = i + 1`), so number and count are one quantity and holes cannot exist; python's `max(lvl)+1` is a faithful stand-in only while nothing is discarded. Alignment of a surviving rung also drifts in python and does not in the EA (T-085). Full account: CORE_LOG.md, entries of 2026-08-16 |
| **GapMaxStopOrders=3 (the chain cap)** | generate_list_order_for_open | settings.gap_max_order_stop | ✅ | native default 3 |
| The iterative TP with before-the-line pendings + the micro bracket (the "fuse") on beyond-the-line pendings | calc_take_profit::get / get_set_tp_if | take_profit.basket_tp_price + _refresh_pending_brackets/_process_fuse_closes | **✅ (2026-07-08)** | the fixed point joins pendings from the deep end; the fuse ±(min_distance+1 pip), its profit folds into the cycle - at the cycle's close AND, since T-501 (30.09.2026), into the end-of-data snapshot of a cycle still OPEN when the tape ends. Before that `_open_cycle_snapshot` carried the live orders only, so `net_profit_liquidation` lost the bracket's realized part (measured -3.2..-3.7 percent of the liquidation profit on AUDCAD pe_at5_n1_tp0, FINDINGS T-496.1; CORE_LOG T-501; tests/test_t501_open_cycle_snapshot.py) |
| Broker stop distance (STOPS_LEVEL, GapMinDistanceFromMarket → adjusted_price) | op_stop case | tick_core._min_distance_from_market | **✅ at STOPS_LEVEL = FREEZE_LEVEL = 0 (2026-07-08, units fixed 09.07); ⚠ UNVERIFIED at a NONZERO level (T-425, 24.10.2026)** | STOPS_LEVEL/FREEZE_LEVEL=0 at this broker (assumption — in task #18's SymbolSpec); fallback max(2×spread, MaxSpread×bit_multiplier)+GapMinDistanceFromMarket. **UNVERIFIED at a NONZERO level (T-425, marked 24.10.2026, from reading the sources; no tester log):** the EA's anchor distance is `layer_market::min_distance_from_open_price_p` (framework/layer/layer_market.mqh:109-129): a nonzero stop_level returns stop_level x point, else a nonzero freeze_level returns freeze_level x point, and only when BOTH are 0 does the spread fallback above run. The port implements ONLY the fallback (`_min_distance_from_market`, tick_core.py:2238-2250; stops_level / freeze_level are read nowhere in python_bridge/engine, only named in comments) at both EA call sites - the op_stop anchor (logic_handler.mqh:378 / tick_core.py:3205) and the fuse bracket (calc_take_profit.mqh:169-172 / tick_core.py:3622). So on a symbol with a nonzero level the anchor, the ladder placement and every distance refusal the real tester can issue are modelled by nothing, and the 'structurally prevented' claim of the next row holds in the 0/0 regime only. Census: 59 of 59 cached specs (the spec.json of every symbol under tick_cache, read 24.10.2026) carry 0/0; the registry records stops_level 7-27 points at Alfa (docs/tasks.yaml T-396 progress_2109b; the T-425 predict says 7-25; not re-measured here). Guards that exist and model nothing: symbol_spec.py:371-383 prints a warning, python_bridge/live/preflight.py A9 (:652-671) refuses a nonzero symbol in live unless ack_stops_level is set. This is the class of the GBPJPY 2026-07-18 incident. Owner of the verification: T-425 (its accept 4: every remaining hole gets an owner in this file; T-501 item 4 names the same hole). **Was missing the ×10 → the anchor sat 45p closer to the market → the EA's market add became a ladder (a49bc09e knee 7 of the tariff night: real market @1.08951 23:14:28, the port — a rung @1.08861 23:14:35 → the TP lines split by 9p → the real hung on 15 knees at −1063). After the fix the 23:14:28 event reproduces exactly** |
| Re-firing an unopened pending (_last_not_open_order_stop) | logic_handler:139-168 | `_pending_ladder_retry`/`_service_pending_ladder_retry` (tick_core.py) | **✅ margin case (2026-07-18, task #107)** | Traced `order_operation_process`'s ONLY reachable failure mode on this project's symbols: `send_stop`'s OrderSend itself does no pre-validation (framework/kernel/mql5/kernel_order.mqh), so a rejection here is either a genuine broker "Invalid stops" (structurally already prevented on both sides by the placement-time min-distance anchor - see the row above - in the 0/0 regime only: a symbol with a nonzero STOPS_LEVEL/FREEZE_LEVEL carries its own open mark in that row, owner T-425, not this one) or `free_check` margin insufficiency (`logic_handler.mqh:646`) - confirmed FIRING FOR REAL in `scripts/_diag_xau6_agentlog.log` (a margin-stress XAUUSD pass nearing a stop-out: pending #19 refused repeatedly, "Следующая попытка будет на новом тике"). Before this fix python neither retried NOR blocked (it silently truncated the ladder AND, worse, fell through to a market order the EA never attempts that tick - `order_operation_process` failing has no no_gap fallback, unlike the two genuine "not a gap" checks earlier in the same function). Now: the refused rung is remembered (`_pending_ladder_retry`) and retried unchanged every tick - never rebuilt, deeper untried rungs stay permanently lost exactly like the EA - until it succeeds or price crosses past it (`is_price_better`), matching `tick_handler`'s exact retry/abandon/return semantics. `_pending_mode_step`/`_build_gap_ladder` are shared code (`VectorizedTickGridEngine` inherits both unmodified) so the fix applies to both engines identically with no separate fast-engine port; benchmarked (not assumed) zero overhead on the common path (2M-tick plain run, no op_stop: 0.40-0.42s before and after) and ~35µs/tick identical on both engines while a retry is actively serviced (linear, no blowup) - only reachable when `gap_control=op_stop` AND the free-margin gate is enabled (off by default, task #56/#61). 8 new tests, `tests/test_pending_ladder_retry.py`. No fresh dedicated real-MT5 A/B run for this exact mechanism (the xau6 log is real evidence of the EA's behavior, not a fresh after-the-fix comparison) - flagged as a good follow-up, not blocking, given the mechanism's narrow default-off reach |
| inc_lot: gap-sized lot (get_for_gap_control) | calc_lot | tick_core._inc_lot_chain/_gap_control_lot | **✅ (09.07, #8)** | last_order: a get_for_gap_control chain over the existing orders' price pairs + last→candidate; the gap boost factor×((dist−step)/step)×GapLotKoef, capped at GapLastOrderKoef×last lot; fills always MARKET (no ladders). min_order+inc_lot: the branch is COMMENTED OUT in the EA — the lot stays the base (ported verbatim). ⚠ the EA's is_gap inside get_for_gap_control has a suspicious overload dispatch (side enum → double price, calc_lot.mqh:81) — the port uses the intended semantics; before bit-parity on an inc_lot set, verify the EA's actual behavior. **UNVERIFIED against the EA source (T-501, 30.09.2026): calc_lot.mqh:81 binds the 5-argument is_gap overload (the order-type code becomes last_price), so under GapControl=inc_lot a BUY level is always a gap and a SELL never; the port implements the intent (tick_core.py:777-796, the NB at :782-787); the suspicion was first noted 09.07 (PROGRESS.txt:1966-1969) but never registered; NOT REACHED while gap_control=op_stop (22 champions, 89 of 89 top-5 cards), in BOTH implementations (T-616.3, docs/reports/T616_mult_stop_gap_lot.txt section 1): the EA's only reader of GapLotKoef / GapLastOrderKoef, get_for_gap_control, is called only from case inc_lot of get_by_last_order (calc_lot.mqh:158-178), while case no_gap and case op_stop share the plain loop `result *= get_factor(i + 1)` (:150-156); the port reaches `_inc_lot_chain` / `_gap_control_lot` only when control == 'inc_lot' (tick_core.py:751-756) and the two fields are read nowhere else (:793-794). So under op_stop the two fields are DEAD, the rungs of an op_stop gap ladder carry plain ladder lots (`rung_lot = self._lot_for_level(lvl)`, tick_core.py:3275; GapMaxStopOrders only shortens the rung count, :3256-3257), not an increased lot, and a note that says otherwise (scripts/t363_geometry.py:65-68, docs/reports/T363_geometry.txt:70) is wrong** |

## 5. Execution and closing

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| Server-side TP on every position | set_tp/set_sl_tp | tick_core (hit_tp → close at the crossing tick's market) | **✅ (2026-07-08, verified empirically)** | real quantized ticks almost never "touch" a TP exactly — the tester executes at the FIRST available price past the level (= the crossing tick's bid); proven by the Monday gap cycles (the real +112 pips of overshoot against the TP-clamped +35). The short-lived "exactly at TP" attempt of 08.07 made every config Python-pessimistic and was reverted (95e7721) |
| Market close of the whole basket at a price worse than _last_tp | is_need_close_orders | tick_core (hit_tp → _close_all) | ✅ | this IS Python's primary close model |
| **Reopening a new cycle ON the TP-close tick** (the server executes TP BEFORE that tick's OnTick → the EA sees an empty side and opens knee 1 immediately; modular closes — daily/worse-than-_last_tp — return instead, no reopen) | the tester itself + tick_handler:120-131 | tick_core._reopen_after_tp_close (both engines + the pending step) | **✅ (2026-07-09)** | the port used to skip the close tick (i=fill_idx+1) and reopen one tick later: a49bc09e's February-cascade seed (real knee 1 at 00:59:16 @1.02918, port 00:59:18 @1.02913 → add thresholds −0.5p → knee 11 missed → the basket never closed on 28.02). After the fix a49bc09e converges 90/90 cycles TO THE SECOND, liquidation profit −264.95 vs the real −239.19 |
| **The 50–200ms execution delay model** | — (the tester has NONE) | fills.ExecutionDelayModel | ≈⚠ | Python-ONLY realism for live trading; a bias source when comparing to the tester. Set min_ms=max_ms=0 for tester A/B |
| Server refusing a TP modify close to price ([Invalid stops]) | visible in the agent log | `_settle_after_mutation`/`_tp_and_hit` (tick_core.py) | **✅ add-level path (2026-07-18, task #105, commit 083dbc9)** / **⚠ FAST per-side engine (tick_core_fast.py add branch :1115-1136, TP branch never reads `_tp_invalid_stage`) has NO add-level fallback - UNVERIFIED (T-501, 30.09.2026): reproduced by the cloud review rv-engine-2 F1, confirmed by a core-digger pass (78 parity tests never reach the case, spy count 0); the reference/interleaved engine is the verified one** / **⚠ ct-timer path VERIFIED-AND-UNMODELLED (2026-08-19, T-107)** | previously ⛔, dismissed as "microscopic impact" WITHOUT ever checking a real log for a symbol where it actually fires - false on GBPJPY: an add-level's recomputed TP landed past market, the real OrderModify was rejected 3x, the EA's manual is_need_close_orders()+timer fallback cost 2 extra ticks and skipped the same-tick reopen - explains the SELL-side add-level cascade (real=331/python=312 cycles/month). See CORE_LOG.md and CLAUDE.md's "no unverified broker-rejection assumption" principle - this is the row that principle was written about. **T-107 (2026-08-19) found the SAME rejection class on EURUSD - where stops_level=0 supposedly made it impossible - via a DIFFERENT trigger the model does not cover: a CT-TIMER TP re-set (no basket mutation). Real log, reproduced in two independent passes (2025.04.30 23:01:06, six failed modifies 1.13250 -> 1.13260 with ask at 1.13258 - a wrong-SIDE check, not a distance check): the EA's ORDER-attached TP goes stale between ct ticks (the log shows the level oscillating 1.13250 <-> 1.13260 at 21:00/22:00/23:01 on an UNCHANGED basket), the racing re-set is refused, and the EA's own module closes at MARKET one tick later (1.13257 at 23:01:08). Python's TP line is virtual and version-cached, so it crossed at its own tick price 22 seconds earlier (1.13259 at 23:00:46). The level FORMULAS agree (the EA requested python's own 1.13260) - what diverges is freshness and the execution path in the race window. MEASURED COST: 2 points on 0.02 lots = 0.04 USD, ONE event per 5-month reference pass, part of the +0.08 (0.009%) total gap of the fixed-tf control. DELIBERATELY NOT MODELLED: porting it means making the order TP stale between ct ticks, which would perturb the bit-verified crossing mechanics (135/135 exact entries) for a sub-dime, sub-yearly effect. Evidence: scripts/_verify_9e0776c0_agentlog.log (July) and scripts/_verify_9e0776c0_EURUSD_2025-01-01_2025-06-01_agentlog.log (August), both tracked; contract pinned by tests/test_tp_wrongside.py. **T-523 (04.10.2026) MEASURED THE SIZE OF THE FAST PER-SIDE GAP ABOVE (T-501's open item), on the review's own tier-correction mix** (corrections -8, -14, -20; seeds 7000-7199; all gap controls; lever ON; after the R1, R2 and R3 fixes): the fast single-side walk parts from the reference on 132 of 200 seeds, the fast interleaved driver on 0 of 200; with the fallback switched off in BOTH engines (`_settle_after_mutation` stubbed) the single-side splits are 0 of 200 as well - so on this mix the fallback is the WHOLE of the single-side gap and nothing else is left. Before the fixes the interleaved driver parted on 54 of 200 (R2 and R3), and the single-side walk on 141 |
| Slippage/requotes/retries (calc_slippage, 5 attempts) | open_lvl | — | **✅ closed by evidence (2026-07-19, task #107)** | swept all 14 saved real agent logs (incl. the margin-stress XAU pass) for requote/off-quotes vocabulary: ZERO occurrences. The tester's market execution fills or rejects (the [Market closed]/no-money classes below/above) - it never requotes; calc_slippage's retry loop is live-trading armor with no tester counterpart to model |
| **Trade-session [Market closed] rejections (daily trade break)** | broker-side, visible as `failed market buy/sell/modify ... [Market closed]` | `TickGridEngine.trade_closed_windows` + `symbol_spec.trade_closed_windows()`, derived from the symbol's **PROBED** `SymbolInfoSessionTrade` (`tools/session_probe/session_probe.mq5` via `scripts/probe_symbol_sessions.py` -> `spec.sessions`) | **✅ opens/adds (2026-07-19, #107)** / **✅ CLOSES + all venue-side fills (2026-08-13, T82)** / **⚠ TP-modify UNVERIFIED** / **⚠ pending+fuse fills INFERRED** | #107 modeled opens/adds only, on the reasoning that "the real EA doesn't gate closes" - true of the EA, FALSE OF THE VENUE, and this row is the second time that distinction cost a quarter. T82's calm-window arbitration (XAUUSD 2023-04..2023-07, filter off, $1M): the tester rejected 8 041 operations and **7 827 were CLOSES** against 214 opens, 100% inside 01:00-01:04, Monday-heavy (the weekend gap arms TPs at 01:00, gold trades from 01:05). Python booked all of them at prices the venue never offered. **MEASURED AFTER THE FIX, AND IT DOES NOT EXPLAIN THE GAP**: python moved +6 263.07 -> +6 275.23 net (liq +1 193.09 -> +1 205.25), i.e. **+12 on a quarter**, while the tester stayed at -1 068.20. The deferral is real and correct - a close refused at 01:00 lands at 01:05 a few cents away, which is why its P&L weight is tiny - but the python-vs-tester divergence on this window is SOMETHING ELSE, still unidentified (see CORE_LOG's correction block). Now gated on EVERY venue-side execution in both engines: TP closes (`_step_tick`, `_pending_mode_step`, the fast interval walk), daily forced closes, guard closes, fuse brackets, pending-stop fills. **CORRECTION, T-345 (18.09.2026): "both engines" meant the two SINGLE-SYMBOL engines only, and the row read as a checkmark over a third driver nobody had checked.** `run_portfolio` carries its OWN copy of the account-guard block (`portfolio.py::_guard_block`) and that copy had NO session check at all, so a portfolio run with any non-zero `close_all_by_*` closed both baskets at a price the venue never offered. The gate is now ported there verbatim from `tick_core.tick_prelude` (`le._trade_session_closed` -> a `guard_market_closed` denial on both sides, no early return), pinned by tests/test_portfolio.py::test_guard_close_defers_to_the_first_tradable_tick, which also asserts K=1 parity with `run_interleaved` on a break window. **Corpus exposure at the moment of the fix: 0 cards of 198 134** - every card that carries a config has all four guard fields at zero, so no published number moved, and both determinism gates are byte-unchanged (the portfolio gate's configs keep the guards at their 0.0 default). The lesson the row now carries: a DUPLICATED evaluator inherits its sibling's checkmark without ever being read - the bite close (`bite_worst_order`, tick_core.py:1811) is the next member of that family and is still ungated in BOTH drivers. Modeled as "the cross is not a trigger this tick" (NOT an early return - that skips the ct deadline the fast engine still fires, and slow==fast parts on it); the fast walk re-searches the next crossing like the gate-blocked-add path; daily-close deferral does not advance `prev_time`, so the crossing stays pending until the session opens. **Windows are no longer guessed**: the probe CONFIRMED #107's empirical values to the minute (XAUUSD trades 01:05-23:55, EURUSD 00:05-23:55), so no anchored number moved - but a symbol with no probed schedule now REFUSES to run instead of silently inheriting the FX windows, and so does a symbol whose weekdays disagree (the minute-of-day model cannot represent it). Determinism reference unchanged, byte-identical: 677.23/505.31/1.3402/183. STILL NOT MODELED: the failed TP-MODIFY inside the break (needs the EA's exact set_tp retry cadence; never bit the 90/90 verification). **INFERRED, NOT LOG-VERIFIED**: pending-stop FILLS and FUSE-BRACKET closes inside a break are now deferred, but #107's census found no evidence in either direction - a closed venue filling nothing is physically certain and was never observed, which is precisely what CLAUDE.md's no-unverified-assumption rule refuses to accept in silence. Deliberately NOT mirrored in the live layer (the broker answers there; 10018 MARKET_CLOSED is a WAIT retcode, a python gate would defer twice) - documented at the divergence in `live/account.py` |
| **Free-margin check before EVERY open (free_margin_check, incl. stop orders' margin)** | free_check | `_margin_gate_allows`/`_free_margin_fn` (tick_core.py) - exact cross-side formula in run_interleaved/run_portfolio; a documented per-side approximation via `make_single_side_free_margin()` in sequential/fast runs (task #56, `run_one_trial`'s `enable_free_margin_check` flag, off by default) | **≈ (2026-07-16, task #61: live-verified)** | live MT5 A/B (see CORE_LOG.md's "SINGLE-SIDE MARGIN GATE" entry): enabling the gate correctly makes python refuse orders and stop out EARLIER/at FEWER trades, same direction as the real EA's 4154 refusals - but no exact quantitative match (real EA stopped out ~19h earlier, at a different margin %) under an artificially extreme stress config; residual gap not root-caused (candidates: fill-order granularity under a very tight grid, or a tick-source difference for that exact live pass - not chased further) |
| Broker stop-out LIVE during the run | the MT5 tester itself | stop_out.py (post-hoc detection+truncation) | ≈ / **⚠ CARRY NOT IN EQUITY - UNVERIFIED (T-346, 18.09.2026)** | convergence confirmed 06.07 (0.8%); live in the interleaved/portfolio drivers (#29/#35). **T-346**: the SINGLE-leg path that builds every card compares realized_balance + PRICE-ONLY floating against the stop-out level - stop_out.py:249/:426 take the same long_pnl/short_pnl as hourly_curves, whose source floating_segments.py:250 is (close_price - open_price) * contract * lot with no swap and no commission anywhere in the file. Swap and commission enter the balance in ONE JUMP at basket close (tick_core.py:1724-1739), while a real broker debits swap EVERY NIGHT and lowers equity at once. The bias is one-sided and strict: while a basket hangs our equity is OVERSTATED by the whole accrued carry, so the modelled stop-out can never fire EARLIER than the real one - only later or never. The same curve feeds the CAPITAL FLOOR (scripts/capital_floor.py:142, scripts/t159_v2_judge.py:87), so the capital requirement is understated by the carry at the worst moment. Measured 18.09 on the 500-card pool: GBPCHF sell carries -527 375 against a price edge of 404 803, i.e. the carry bill exceeds the entire price edge of that side. CORE_LOG.md:5247 reads as a refutation ("the stop-out already includes them via _accrued_open_costs") but that function lives only in portfolio.py and the interleaved account path, NOT in stop_out.py; UPDATE 31/32 fixed three guard evaluators of that same family and left this one untouched. **T-481 (28.09.2026), FIXED - the floor after a TRUNCATED breach counted the breach loss twice**: the equity stream took its balance from the truncated cycles (which book the basket open at the breach as a loss at breach.time) and its floating from the raw engines, where the same basket kept hanging. Since the fix the truncated account is FLAT from breach.time (equity_metrics_streaming's liquidated_at), so equity_max_drawdown, initial_equity_drawdown_*, the equity ulcer and equity_recovery_factor of a truncated stop-out describe the account that actually died; T58_EURUSD fold0 4bb33e1c at 10 000 went from 25 737.35 to 9 896.93 against 9 866.25 real at the breach (initial_equity_drawdown_max now 9 866.25 exactly; the 30.68 left is the equity peak above the deposit before the breach) - CORE_LOG's T-481 entry. The hourly curves and the payload's cycles stay RAW on purpose - they are one consistent pair describing the unconstrained run |
| **Ledger modes (piggy-bank / withdrawal): TWO MONEY RULES IN ONE RUN** | - (the real Setka has no withdrawal, and the MT5 tester has no money withdrawal at all - said in the code at tick_core.py:3917, so neither mode is verifiable by an agent log by construction) | in-run `_sweep_tick` + `_balance` (tick_core.py:3922-3931) against post-hoc `ledger.run_withdrawal` (ledger.py:64-110) reached from stop_out.py:607 | **WARN UNVERIFIED - OWNER T-443 (23.09.2026)** | The mode travels as a STRING: run_fixed_pass.py:129 passes it as `use_ledger_sweep`, supervisor_worker.py:784 forwards it, and tick_core.py:4165 tests it BOOLEAN (`if ledger_sweep:`). `"withdraw"` is truthy, so the IN-RUN branch is always `_sweep_tick` - the CONFISCATION rule (every positive increment of realized total leaves the account), never the withdrawal rule. `_balance()` subtracts that total and feeds three consumers: the money-management lot (tick_core.py:705, armed only by `currency_for_min_lot > 0`), the account guards (tick_core.py:4194, armed only by a non-zero `guard_*` field) and the in-run stop-out (`_account_equity`, tick_core.py:4032 - inert on this path, which passes `stop_out_level_percent=None`, supervisor_worker.py:784). The post-hoc detector then scores the SAME run with `run_withdrawal`, where only the excess above the reference deposit leaves. The two balances are strictly ordered - confiscation is never above withdrawal - so the in-run rule is the HARSHER of the pair and the bias is one-sided: a run can open fewer or smaller orders than a true withdrawal run, never more. **CORPUS EXPOSURE AT THE MOMENT OF WRITING: 0 of 21 champion cards** - not one sets `currency_for_min_lot` and not one sets any `guard_*` field above zero, so no published number moves and every withdrawal arm in the cards stands. Recorded rather than fixed on purpose: the cure is one line of normalisation in live-imported engine code, and rewriting that while the price is measured at zero is the more expensive of the two risks |
| BiteOrder_ByDrawdownPercent ("bite off" the worst order) | bite_worst_order (logic_handler.mqh:919-980) | TickGridEngine.bite_worst_order + the run_interleaved branch | **✅ (09.07, #7; interleaved only)** | candidate = the order whose removal moves the remainder's wavg closest to the market; realized like a fuse (into the cycle at close, into the balance now - and, since T-501 (30.09.2026), into the end-of-data snapshot of a cycle still open when the tape ends); a per-side interval timer from run start |
| CloseAllOrders_By{Profit,Drawdown}{Percent,Money} (account-level) | entry_point tick_handler:297-340 | AccountGuards.close_all_by_* (run_interleaved) | **✅ (09.07, #7; interleaved only)** | both baskets close at market ON the trigger tick (the EA's zero-timer module fires inside the same tick's handlers, no reopen); a drawdown trigger with _StopTrade = a permanent open block (_is_block_work is not reset by reset_vars). **"Interleaved only" is ENFORCED since T-477 (28.09.2026)** for this row and its two neighbours (bite, StopTrade) and No1Order: run_one_trial raises ValueError when an armed guard would reach the per-side driver - run without --interleaved, or with --interleaved silently falling back (direction not both, a delay, a pickled checkpoint). Before that such a run came back as a copy of its unguarded control (T-366 mini-run: GBPUSD, guard 7000, floating minimum -11311, not one fire). A modifier alone (the bite interval, the stop-trade flag) is inert on every driver and is not refused |
| StopTrade_ByDrawdown* (trade block on drawdown) | mark_block_work_by_stop_trade + the entry_point:439-501 hysteresis | AccountGuards.stop_trade_by_* (run_interleaved) | **✅ (09.07, #7; interleaved only)** | a latch: enters at ≥ ON, holds while ≥ OFF, releases below OFF; every tick blocks ONLY the worse side (the smaller floating); blocks opens (first orders + adds) |
| **NO EA COUNTERPART — `close_basket_at_level` + `reopen_after_depth_close_{hours,steps}` (Т80, 2026-08-14; live test owned by T-245)** | — (the real Setka v1.43 has no such behaviour) | `_note_depth_after_fill`/`_maybe_close_by_depth`/`_depth_gate_blocks` (tick_core.py, inherited unchanged by the fast engine) | **⚠ NEVOD-ONLY — a run with any of these set does NOT claim identity with the real bot** | Per-side basket-depth trigger: when THIS side's basket reaches knee k it closes at market, the other side is untouched, and a re-entry gate holds that side out until a delay in the symbol's own trading hours and/or a retracement in grid steps from the close price is met (both ANDed when both are set). §7.1's static-vs-adaptive principle applies in full: `static_engine_settings()` ZEROES all three, so a leg that claims MT5-identity genuinely is; `search_space.setka_incompatibility_reasons()` reports them, which is what stamps the CARD's own `mt5_compatible` column and refuses the `.set` export. Depth is counted as `len(orders) + _fuse_closed_count` — exactly what `GridCycleResult.levels` reports and what the depth-toxicity table k is chosen from — NOT `_all_order_count()`, which adds pending rungs and measures the ladder ceiling instead. Armed at every path that raises the filled count (ordinary add AND the pending-rung fill loop, which can cross k by several knees in one tick), hence `>= k`. Bit-identical when off: determinism gate 677.23/505.31/1.3402/183 unchanged after the change; full suite 1901 passed. **⚠ BROKER-SIDE REJECTION UNVERIFIED, AND UNVERIFIABLE BY CONSTRUCTION**: the depth close is a market close of several positions at once, and no real MT5 log of this behaviour exists or can exist, because no EA performs it. Stops/freeze-level distance, requotes and no-money refusals on that close are therefore NOT modeled and NOT observed — per CLAUDE.md's standing principle this is recorded as UNVERIFIED, not as "microscopic". The nearest evidence is the ordinary `_close_all` path this reuses, whose rejection classes were swept in #107. **⚠ APPROXIMATION in the delay gate**: trading hours are counted from the probed intraday session windows with Saturday and Sunday dropped whole; a broker that trades Sunday evening makes the count LOW, i.e. the gate holds LONGER than asked — the safe direction for a gate whose job is not to re-enter too early. **NOT AVAILABLE LIVE**: `LiveTickGridEngine.__init__` raises `NotImplementedError` if any of the three is set — the live layer has its own tick loop and `_close_all` and nothing there drains the trigger flag, so a live run would otherwise trade WITHOUT the rule while its config claimed it had it |
| **NO EA COUNTERPART — `close_basket_at_floating_money` (T-151 money TAKE, 2026-08-25; T-242 money STOP, 07.09.2026)** | — (the real Setka v1.43 has no such input at all. Newer Setka versions do ship a money stop, `S/B_CloseOrders_ByDrawdown_For001Lot`, and it is NOT ported: the sources do not exist here and re-creating it from the vendor's description is deferred — D-001 in docs/tasks.yaml. Any config claiming MT5 identity carries it as zero) | `_money_close_trigger` + `_money_close_dir_buy` + `_maybe_close_by_money` (tick_core.py, inherited by the fast engine and by the live twin); the crossing searches in tick_core_fast.py (pending skip + event walk) and tick_core_fast_interleaved.py (`_SideWalk`) | **⚠ NEVOD-ONLY — a run with this set does NOT claim identity with the real bot** | Per-side basket close when THIS side's floating profit NET of the full closing costs (accrued swap + entry commission + exit commission, `order_cost_usd`'s exact model) reaches X account-currency units. **The SIGN chooses the lever**: X > 0 is a money TAKE (close at net >= X, the T-151 behaviour, comparison in the basket's own direction); X < 0 is a money STOP (close at net <= X) and the comparison flips, `dir_buy = is_buy XOR (X < 0)`, with the opposite chunk extreme in every fast-engine prefilter. **Until 07.09.2026 the negative half did not exist and was a trap, not a stop**: `_money_close_trigger` inverts net(p) = X for any sign, so for X < 0 the trigger price lands on the LOSING side of the basket and the hard-wired ">= trigger" test was true from the first tick — the basket closed instantly at ~0 and re-opened. Measured on EURUSD 2025-01-06..01-11 with the gate's reference config: X = -50 on both sides gave 58 618 trades and net -2 813.98 against the base's 7 trades and net +28.78. T-151's archived "a negative threshold is lawful" described the absence of a VALIDATOR check, never a stop. **APPROXIMATION, both signs**: the close fires at the crossing tick's own market price, so the booked figure overshoots the threshold — on a dense tape by a cent or two, on a gap arbitrarily far. This is a model, not a guaranteed stop; no broker-side guarantee is claimed. `_correct_price` rounding of the trigger itself can also leave the booked figure a cent short of |X|. **Bit-identical when off**: determinism gate after T-242 unchanged — 677.83 / 505.31 / 1.3414 / 1.128 / 600.8892 / 3.704 / 183 trades / stopped_out False on the 14 984 349-tick EURUSD tape. And inert when armed above the window's own reach: the same week at X = -50 reproduces the base exactly (7 trades, net +28.78, the week's equity drawdown never gets to 50); it bites where it can reach — X = -10 gives 10 trades and net +1.55, X = -5 gives 9 trades and net -1.34, X = -2 gives 20 trades and net -0.49. **⚠ BROKER-SIDE REJECTION UNVERIFIED, AND UNVERIFIABLE BY CONSTRUCTION**, exactly as for the depth close above: no real MT5 log of this behaviour exists because no EA performs it; stops/freeze-level distance, requotes and no-money refusals on the multi-position market close are not modeled. The venue gate that IS modeled is the trade break ([Market closed] -> `money_market_closed`, retried per tick like the TP). **UNVERIFIED LIVE**: `LiveTickGridEngine` inherits the check mechanically through `_step_tick`, but has no live parity test of its own (unlike the depth close's tests/test_live_depth_cutoff.py) — keep the field at 0 live until one exists. **Optimizer band untouched**: `search_space._NEVOD_ONLY_BANDS` still samples (0.0, 10.0), i.e. the take only; the stop is reachable by hand-built configs and by campaign arms, never by the sampler |
| **NO EA COUNTERPART - PARTIAL EXIT: partial_exit_* (T-351, 18.09.2026)** | - (the real Setka v1.43 closes a side whole or not at all; it has no input and no behaviour of this shape) | _partial_exit_arms / _maybe_partial_exit / _pe_candidate / _partial_exit_anchor / _partial_exit_level (tick_core.py), the interval-walk branch in tick_core_fast.py and the candidate in tick_core_fast_interleaved.py | **WARNING NEVOD-ONLY, AND BROKER-SIDE REJECTION UNVERIFIED - OWNER T-351** | Per-side lever: while the side holds partial_exit_at_level live knees (and-or the basket has aged partial_exit_after_hours since birth or since its last drain), the n DEEPEST knees are closed at market through _force_close_order and the rest of the ladder keeps trading; after the first drain the tier take is scaled by partial_exit_take_factor, floored at breakeven. A drain that would EMPTY the basket is refused. Depth for the ARMING predicate is the LIVE order count; GridCycleResult.levels still counts the drained knees, so the depth-toxicity table is unchanged (for a cycle still OPEN at the end of the data this holds since T-501, 30.09.2026 - before that the end-of-data snapshot counted the live knees only and carried none of the drained knees' realized money, see CORE_LOG T-501); the level assignment keeps the high-water number, so a re-add after a drain is a new deeper knee and not a repurchase of the one just sold. static_engine_settings() neutralises all five fields (the take factor is neutral at 1.0, NOT 0.0) and search_space.setka_incompatibility_reasons() reports them, so the card's mt5_compatible column carries the mark and the .set export refuses. **WARNING BROKER-SIDE REJECTION UNVERIFIED, AND UNVERIFIABLE BY CONSTRUCTION (T-351 owns it)**: the drain closes n positions at market in one instant and the engine assumes ALL n execute at that tick's price. Stops- and freeze-level distance, requotes, a partial fill of the batch, a no-money refusal and a re-quoted second leg are NOT modeled and NOT observed - no real MT5 Tester agent log of this behaviour exists or can exist, because no EA performs it. The nearest evidence is the _force_close_order path this reuses (stop-out liquidation) and the bite of T-349, whose own rejection classes are equally unobserved. **TRADE-BREAK GATE IS MODELED**: the drain is refused inside the symbol's trade break (gate_denials key partial_exit_market_closed) and lands on the first in-session tick - unlike a price-crossing trigger the predicate is a STATE, so without the gate a basket parked at the ladder ceiling over a weekend would be drained at a price the venue never quoted. **NOT AVAILABLE LIVE**: LiveTickGridEngine.__init__ raises NotImplementedError when any of the five fields differs from its neutral value - the drain removes positions from the MODEL only, so a live run would keep them in the broker's book while the config claimed they were gone. Bit-identical when off: the whole observable output of a 4 000-tick two-sided run (cycles, realized, swap, commission, gate denials and the floating/margin/lot curves through both single-side engines and both interleaved drivers) is byte-identical to the same dump taken at the pre-change commit, sha256 dfcd5180a954b47b96b22ad79c6f265e63e91d61880d2ff11f29193d05be2c67; guards in tests/test_t351_partial_exit.py (marker guard). **T-523 (04.10.2026, R3 of the dw-01 review): A DRAIN NOW ENDS THE "Invalid stops" COUNTDOWN OF THE OLD TAKE** - `_maybe_partial_exit` (the one node of this drain and of the risk-off mode H) resets `_tp_invalid_stage` and `_suppress_reopen_once` after a drain that fired. This CHANGES T-351 where the depth arm drained a basket whose last add had armed the fallback (a negative level-1 correction with tp_avg): the survivors were force-closed at market one tick after the drain, booked "tp"; now they keep their take (the review's scene: -11.6 before, -1.96 after). Cards of that coincidence computed before T-523 on the reference or the interleaved driver are suspect - not enumerated; the fast single-side walk outside the op_stop pending mode never arms the fallback (row 182), so its cards did not carry the hole. Contract and its rejected alternative: the survivors' row of T-514 below |
| **NO EA COUNTERPART - TAKE DECAY: take_profit_decay_after_hours / _frac (T-134, 23.08.2026; строка заведена 20.09 по T-383)** | - (the real Setka v1.43 has no age-driven decay of the tier take: nothing in logic/ scales tp_pips by a basket's age) | `_scaled_tp_price` (tick_core.py:895-920), applied at tick_core.py:931 | WARN UNVERIFIED (T-383) | UNVERIFIED 20.09 (T-383). The lever multiplies the tier take by (1 - frac) and CLAMPS the result at zero (`dec_pips = max(0, int(round(base_pips * scale)))`, tick_core.py:916), while the unlevered path has NO clamp either here (take_profit.py:149-150) or in the EA (calc_take_profit.mqh:67). Where the tier take is NEGATIVE - tier formula 4 - n on CADCHF buy (take_proffit=3, level1=2, corr=-1), reached inside real depth on 4 of 36 champion sides and by knee 15 on 115 of 1000 pool sides - the lever RAISES the exit bar instead of lowering it. Most of that raise comes from the multiplication, not the clamp: at frac 1.0 the scale is 0 and the clamp is inert entirely. NOT A REGRESSION OF THE LEVER: the EA rescues that case in its ct branch (breakeven + noloss_fixpips, logic_handler.mqh:214-218), which our port never reaches because of the gate defect recorded on the ct-timer row above (T-338) - so the clamped target is CLOSER to the EA than the unclamped one, and the real defect lives in the UNLEVERED path. No real MT5 comparison of this lever exists, and tests/test_t134_take_decay.py carries no case with a negative tier take |
| **NO EA COUNTERPART - AGE CLOSE: close_basket_at_age_hours (T-362, 20.09.2026)** | - (the real Setka v1.43 has no age trigger of any kind: nothing in logic/ reads a basket's birth time to decide a close) | _close_by_age_deadline / _maybe_close_by_age (tick_core.py), called in BOTH step loops of tick_core (_step_tick and the shared _pending_mode_step) - and in NO fast walk: the single-side fast engine's event walk never calls it, and the fast interleaved driver reaches it only on the ticks it visits for another reason | **WARNING NEVOD-ONLY, LIVE PATH UNVERIFIED - OWNER T-362** / **WARNING FAST-DRIVER TIMING UNVERIFIED - OWNER T-477** | Per-side lever: once the basket has existed close_basket_at_age_hours CALENDAR hours since its FIRST knee, it is closed whole at market with close_reason basket_age. AGE CLOCK IS SHARED WITH T-134 ON PURPOSE - the deadline has the identical shape to _decay_deadline (orders[0].open_time plus a numpy timedelta), because two age levers measuring age differently would be a trap for the next reader. **CORRECTED 28.09 (T-477): this row used to add that "the shared shape hands the fast engines a ready candidate" - it hands it, and neither fast driver takes it.** The decay deadline IS a candidate of both fast walks; the age deadline is a candidate of neither. (1) The single-side fast engine (VectorizedTickGridEngine.run, tick_core_fast.py) does not evaluate the lever in its event walk at all: on the T-477 synthetic tape (buy ladder, 0.1 lot per 20 pips, age 0.25 h) the reference TickGridEngine closes 5 baskets by age, the fast engine 0. Since T-477 run_one_trial REFUSES the lever on that driver (per_side_ignored_levers) instead of returning a run without it. (2) The fast interleaved driver closes LATE: the deadline is not among _SideWalk.candidate's visited ticks (tick_core_fast_interleaved.py:244-419), so the close lands on the next tick visited for another reason (a ct-timer deadline, an add or take crossing, a schedule row) - on the same tape at a 0.5 h age the slow run_interleaved closes ON each deadline, the fast driver 24-41 s after it with the ct timer at 90 s and 35-129 s after it with the timer off (the lag is bounded by the ct cadence only while TakeProffitControlTiming is on, and every late close shifts the next basket's birth, so the paths part); median about 30 s and maximum 86-144 s on the T-362 cards (core-digger, 28.09). The cure is the decay deadline's own pattern (a candidate in _SideWalk.candidate and in the single-side walk), NOT applied here on purpose: it moves every T-362 card computed on this driver, and that re-judgement is the owner's decision. ORDER IN THE TICK IS PART OF THE CONTRACT: the call sits AFTER the take-profit block in both loops, so a basket that can close on TARGET on the very tick the deadline passes closes on target; the deadline is a STATE and fires on the next tick regardless - the next VISITED tick on the fast interleaved driver. Pinned by test_take_profit_is_checked_before_the_age_close, which asserts the call order in the source rather than pretending a synthetic tape can land both events on one tick. **TRADE-BREAK GATE IS MODELED**: the close is refused inside the symbol's trade break (gate_denials key age_market_closed) and lands on the first in-session tick - same venue rejection as the take, the money close and the partial drain, and it belongs to the market-close family T-349 enumerates. **BROKER-SIDE REJECTION OTHERWISE UNVERIFIED**: the close routes through _close_all, whose own rejection classes (requote, no-money, freeze distance) are as unobserved here as everywhere else; no real MT5 Tester log of an age close exists or can exist, because no EA performs one. **NOT AVAILABLE LIVE**: LiveTickGridEngine.__init__ raises NotImplementedError when the field is non-zero. Unlike the partial exit, the mechanism here is probably inherited CORRECTLY - the close goes through this class's own _close_all, i.e. through the port, exactly as the depth cutoff does after T-115 - but it has NO live parity test of its own, and the standing principle forbids the "this can't matter here" assumption however likely it is to hold. The refusal comes off together with a depth-close-style live parity test, not before it. static_engine_settings() zeroes the field, so a run claiming identity with a real .set dispatch cannot carry it. Bit-identical when off: guarded by test_off_by_default_and_byte_identical (basket trace, order count and realized total of a 100-basket hanging tape) and by the single-leg determinism gate; guards in tests/test_t362_age_close.py (marker guard) |
| **NO EA COUNTERPART - SWAP IN THE NO-LOSS LINE: noloss_swap_mode (T-415, 23.09.2026)** | - (the real Setka v1.43 DOES write `commission + swap` into the line, framework/tool/tool_take_profit.mqh:59, but MT5 reports the ENTRY deal's swap as 0 for an OPEN position, so the term is always zero in practice - proven on dda15b8f, see the row above. The MT4 build of the same EA WOULD include live swap via OrderSwap(), so this lever is closer to MT4 than to MT5, and that is a reason, not evidence) | `_accrued_open_swap` / `_update_tp_swap` / `_tp_swap_term` (tick_core.py, called from BOTH step loops), the `extra_cost` argument of `basket_tp_price` (take_profit.py), the day-boundary interval caps in tick_core_fast.py (event walk AND pending skip) and the `tp_day` key in tick_core_fast_interleaved.py `_SideWalk` | **WARNING NEVOD-ONLY, BROKER-SIDE UNVERIFIED - OWNER T-415** | ЗАЧЕМ: линия безубытка не знает про накопленный керри, поэтому долго висящая корзина закрывается по цели "безубыток плюс отступ" и всё равно в минусе. Измерено на EURUSD-чемпионе 22.09: ВСЕ ПЯТЬ убыточных корзин из 940 - долгожители 2-5 месяцев, суммарно -357 против +5306 валовой. ТРИ РЕЖИМА: `off` (умолчание, поведение советника слово в слово), `cost_only` (член применяется ТОЛЬКО при отрицательном накопленном свопе, цель уезжает ОТ рынка), `both` (обе стороны). **НЕСИММЕТРИЯ - РЕШЕНИЕ, А НЕ НЕДОСМОТР**: у стороны с ПОЛОЖИТЕЛЬНЫМ свопом (sell, +2.85 по решённой ставке) член двигает цель НАВСТРЕЧУ рынку и прямо учащает класс брокерского отказа "Invalid stops", который движок ловит только post factum (`_settle_after_mutation`) и расстояние stops_level/freeze_level не моделирует нигде. Поэтому `both` помечен UNVERIFIED отдельно от `cost_only`, и умолчание не он. **ИНВАРИАНТ БЫСТРЫХ ДВИЖКОВ СОХРАНЁН ЯВНО**: шапка tick_core_fast.py утверждает, что цель не двигается сама между событиями; со взведённым рычагом она двигается в КАЖДУЮ полночь, и утверждение держится только потому, что интервал обрезан границей суток (тот же приём, что у денежного закрытия T-151). Ошибка в обрезке видна ровно в tests/test_t415_noloss_swap.py::test_slow_fast_agree_with_lever_on и больше нигде. **BIT-IDENTICAL WHEN OFF**: ворота детерминизма после правки не сдвинулись - 677.83 / 505.31 / 1.3414 / 1.128 / 600.8892 / 3.704 / 183 trades / stopped_out False на ленте в 14 984 349 тиков; плюс `extra_cost` по умолчанию НЕ складывается вовсе (`if extra_cost:`), чтобы не сдвинуть результат на один ulp порядком сложения. **ПАРИТЕТ ТРЁХ ДВИЖКОВ ПРИ ВКЛЮЧЁННОМ РЫЧАГЕ** проверен на ленте-висяке, и отдельным тестом проверено, что рычаг ВЫСТРЕЛИЛ (иначе паритет пуст - урок T-351). **BROKER-SIDE REJECTION UNVERIFIED, И НЕПРОВЕРЯЕМО ПО ПОСТРОЕНИЮ**: настоящего лога MT5, где тейк стоит с учётом свопа, не существует и быть не может - советник так не делает. **NOT AVAILABLE LIVE**: живой слой рычаг не получает; поле обязано остаться "off" живьём, пока нет паритетного теста живого пути. `static_engine_settings()` выключает поле наотрез, `search_space.setka_incompatibility_reasons()` его сообщает, так что колонка mt5_compatible карточки несёт метку и экспорт в .set отказывает |
| **NO EA COUNTERPART - SELECTIVE RISK-OFF: riskoff_windows / riskoff_book_lots_base_{buy,sell} / riskoff_keep_lots_base_{buy,sell} (T-514, 02.10.2026)** | - (the real Setka v1.43 has no calendar gate of any kind and no reaction to the size of its own book: nothing in logic/ reads a window of time or a lot total to decide a close) | `_riskoff_volume` / `_riskoff_heavy` / `_riskoff_gate_on` / `_riskoff_armed` / `_riskoff_candidate` / `_maybe_riskoff_flatten` (AFTER the take and the age close, in BOTH step loops of tick_core) / `_maybe_riskoff_drain` (in the T-351 slot, reached through `_maybe_partial_exit` and `_pe_candidate`), engine/riskoff.py (window parse, bisect lookup, payload); a candidate in `_pending_skip_candidate`, `rf_next` plus a flatten branch in the event walk (tick_core_fast.py) and a candidate in `_SideWalk.candidate` (tick_core_fast_interleaved.py); the `riskoff_stats` key of the run payload (loadtest/supervisor_worker.py) | **WARNING NEVOD-ONLY - OWNER T-514; THREE BROKER-SIDE / ACCOUNTING ROWS BELOW ARE UNVERIFIED (T-514)** | A causal per-day GATE (`riskoff_windows`, a global list of [start, end) windows, naive ISO datetimes in the tape's own clock, parsed once into sorted merged arrays and looked up by bisect - lazily, no per-run setup) AND a HEAVY book on THIS side (live open volume, lots summed in integer volume-grid units, >= `riskoff_book_lots`, 0 = side off) make the side perform ONE reaction, selected by `riskoff_keep_lots`: keep == 0 is mode F (FLATTEN: the whole side closes at market through `_close_all`, cycle close_reason `riskoff`, the grid restarts through the ordinary flat-side flow on the NEXT tick - a module close has no same-tick reopen); keep > 0 is mode H (DRAIN: the outermost knees by level close until the open volume is <= keep, never the last order - an empty basket is mode F's job - through the T-351 machinery: `_force_close_order`, the ladder high-water floor so the adds do not re-buy the knees just sold, `_fuse_realized` / `_fuse_closed_count`, `_record_margin`; the T-351 counters `_partial_exit_count` / `_partial_exit_last_time` are NOT touched, so the survivors keep their take and a T-351 age arm is not re-anchored). The predicate is a pure STATE and holds no latch: a drain ends at volume <= keep < book, so it is false until knees beyond the floor make the book heavy again, and nothing besides the T-351 floor tuple has to cross a fold boundary. ORDER IN THE TICK IS PART OF THE CONTRACT: F sits behind `_maybe_close_by_age` and the take (a basket that can close on its target on a risk-off tick closes on it); H sits in the T-351 slot (after the money close, before the take, so the take of THIS tick is the post-drain one). Pinned in the source by test_the_flatten_sits_after_the_take_and_the_age_close_in_both_loops, and in behaviour by test_the_age_close_wins_a_same_tick_tie_with_the_flatten. **THE FLATTEN ENDS THE BASKET'S "Invalid stops" FALLBACK STATE TOO (second commit, independent review, concern 2)**: `_tp_invalid_stage` (armed by `_settle_after_mutation` on an add whose fresh take is already past the market - a negative level-1 take correction does that on deep adds - and run down by `_tp_and_hit`) and its companion `_suppress_reopen_once` are cleared by NOTHING at basket end or birth, and F fires on the tick right after the add that made the book heavy, so the next basket's first knee used to be force-closed a tick after its birth (a cycle with no EA analogue that the fast single-side walk, which never arms the fallback, does not have). `_maybe_riskoff_flatten` now resets both right after `_close_all`; two tests are red without it (slow, fast single-side and both interleaved drivers). The other whole-side closes share the hole and are NOT changed - see item 3 of FOUND ALONG THE WAY below. EVALUATION POINTS: the reference loop asks every tick; the walks need only the first tick of a gate window on an already heavy book and every fill inside a window (an add ends an interval and the next candidate sees the new book) - `_riskoff_candidate` returns the interval's first tick when the side is armed now (a reaction the trade break refused retries per tick) and otherwise the first tick at or after the next window start; a window start where the tape has no tick lands on a tick outside every window, a harmless false positive. **TRADE-BREAK GATE IS MODELED**: both reactions are refused inside the symbol's trade break (gate_denials key `riskoff_market_closed`) and land on the first in-session tick if the gate is still on. **THE PAYLOAD ANSWERS FOR ITSELF**: `riskoff_stats` = {fired_flatten {buy, sell}, fired_drain {buy, sell}, drained_lots, events [[time, side, kind ("flatten" or "drain"), lots_before, lots_after, realized_pnl], ...], armed {buy, sell}}, emitted ONLY when the CONFIG sets a risk-off field (an ordinary card stays byte-for-byte what it was). It exists because run_one_trial keeps only the config keys its own SupervisorConfig knows: a farm worker on a stale copy of the code returns the OFF baseline for a config that asked for the lever and nothing on the card says so - riskoff fields set in the config and `riskoff_stats` absent from the payload means the run did NOT execute the rule; `armed` false on a present key is a worker that knows the lever and was told to switch it off (static mode). `events[].time` is str() of the tick time, the form a cycle's close_time has, so a flatten joins its cycle by string equality; `realized_pnl` is the move of realized_total across the reaction, in the engine's own money units (the static conversion; --conversion-mode fast re-values cycles afterwards, not these events). **HALF-SET CONFIGS ARE LOUD**: SupervisorConfig.validate() refuses windows without any book threshold > 0 and any threshold without windows (each is a silent no-op that would read as "the lever does nothing"), keep >= book, keep > 0 on a side whose book is 0, negatives, malformed windows (unparseable, timezone-aware, reversed, empty, unsorted or overlapping), and - since the independent review of the first commit - a book below 4 x lots_base_<side> on a side whose book is > 0 (the CHURN FLOOR: a book of one first lot is heavy at birth, so F would flatten the side every second tick for the whole window; a couple of first lots is reached by the second knee of every basket and H re-fires at every deeper knee; the floor is judged against the config's own first lot, so it is silent for a side with balance-scaled lots, where the first lot is only known at run time - the arm builder asserts it there; the engine itself takes any book). static_engine_settings() neutralises the three engine fields (windows, both thresholds) and search_space.setka_incompatibility_reasons() reports them, so the card's mt5_compatible column carries the mark and the .set export refuses. **PARAM_HASH IS BLIND TO THE LEVER, ON PURPOSE AND WRITTEN DOWN**: the fields are not in TUNABLE_FIELDS (no measurement names a band), catalog.hashing.param_hash covers TUNABLE_FIELDS only, so two configs differing only in the lever hash alike; callers that dedupe by param_hash ALONE would hand back the OFF card for a risk-off request: scripts/pilot_community_sets.py:349 (`catalog.find_by_param_hash`), scripts/walk_forward.py:370 (`param_hash(card.get("config"))`, the carry-over chain key and the top-k GROUP BY) and scripts/drift_financing.py:417 (`card_param_hash`), and - added at the second commit - the lookup they go through, python_bridge/catalog/store.py:638-646 (`find_by_param_hash`; the card write is :435-448), python_bridge/catalog/freshness.py:233 (safe where a fingerprint is passed), the hypothesis blacklist python_bridge/catalog/hypotheses.py:268 (`check_blacklist`) and the read-only census scripts/t482_reuse_census.py:27; the full-config fingerprint (catalog/fingerprint.py, T-504) hashes the whole dict and DOES see the windows. **THREE OPTIMIZER CONFIG FILTERS CAN NEVER CARRY THE LEVER**: python_bridge/optimize_supervisor_config_fast.py:596-600, python_bridge/black_sheep_reopt.py:108 and python_bridge/trading_block_optimizer.py:194 build the worker's config as `{f: getattr(cfg, f) for f in TUNABLE_FIELDS}` (the first adds four campaign execution flags), so a config that goes through them reaches the worker with the lever OFF, silently - drive run_one_trial with the whole config dict instead. **NOT AVAILABLE LIVE**: LiveTickGridEngine.__init__ raises NotImplementedError when any of the three fields differs from its neutral value (windows [], thresholds 0.0) - mode H removes positions from the MODEL only (`_force_close_order` sends the broker nothing), mode F has no live parity test, and the gate windows are never fed live. **BIT-IDENTICAL WHEN OFF, PROVEN ON THE PRE-CHANGE COMMIT**: the whole observable output of a 4 000-tick two-sided run (cycles field for field, realized, swap, commission, gate denials, floating / margin / lot curves at full precision, the open book; swap and commission on, a daily trade-break window; an OU tape with two gap shocks, seed 514, 25-26 cycles a side) through the slow and the fast single-side engine and the slow and the fast interleaved driver, both sides, is byte-identical to the same dump taken at commit b1b23b24 BEFORE any edit - per-variant GRAND sha256 4439390182aad5ec2198333a5c78535b5cf0ee0826e04e0ce464a2ded8cc8895 (plain), fd4801ddb4ebda33400e6029e14d8c13de972d54fe3db16e4eb217ede8910e31 (T-351 on) and 61e358fc7952432fc526644031da32ec33c6d36f8d119721d66dfd4230f1a281 (age close on) - and byte-identical again with the three fields passed at their defaults explicitly. Per-tick cost with the lever off is unchanged (60 000-tick reference run, best of five: 1.26-1.29 s against 1.32-1.35 s at the pre-change commit - the T-351 master switch is now tested inline in `_maybe_partial_exit` and `_pe_candidate`, which pays for the one extra attribute test). **SLOW == FAST, NOT ASSUMED**: tests/test_t514_riskoff.py runs slow, fast single-side and BOTH interleaved drivers on a fall-shelf-rise tape for both modes and both sides (cycles, events, realized, floating curve to 1e-6, margin and lot curves), in plain mode, in the op_stop pending-ladder mode (with a spy proving the skip candidate was consulted and the lever fired through the shared pending step), with a trade break, with swap and commission, with T-351 on in the same slot, across a carry-over cut, and end to end through run_one_trial on the per-side and the interleaved driver behind patched cache calls (the T-477 harness: payload key, armed flag, half-set refusal); a randomised fuzz (221 seeds: tapes with gap shocks, 1-5 windows from 1 minute to 12 hours, thresholds 0.05-0.8 lots, drain targets, trade breaks, swap and commission, T-351 on in half of the later ones, nonzero execution delay on 61 of them; 982 reactions fired on the slow single-side engines, the interleaved pairs compared on every seed but the delay ones) found NO divergence the lever caused. It DID find a pre-existing one, see below. The T-362 lesson (an age close that skipped the vectorized walks became the T-477 incident) is why the three candidate sites are pinned in the source (test_every_walk_asks_for_the_riskoff_candidate_and_both_loops_call_the_flatten). **FOUND ALONG THE WAY, NOT FIXED (recorded for the registry)**: (1) with trade_closed_windows = [(30, 90), (600, 660)] the slow and the fast SINGLE-SIDE engine part with the lever OFF - five seeds of 221 (45, 60, 91, 118, 207), every one reproduced on the pristine pre-change tree, e.g. a basket closing at 02:03:50 with 9 levels (slow) against 02:04:20 with 10 levels (fast), and in seed 91 the interleaved pair parts as well. Bisected on seed 45 and no further: it needs the op_stop gap ladder AND a break window - with gap_control = "no_gap" it vanishes, with the break windows removed it vanishes, the window (30, 90) alone reproduces it and (600, 660) alone does not, the ct timer and the costs make no difference, and the gate_denials counts are equal on both sides (add_market_closed 620 each) - so it is the pending-ladder path (the shared pending step against the fast skip) meeting a venue break, UNVERIFIED which branch. The break windows (0, 5) and the single window the lever's own parity tests use never parted, and those tests assert that the OFF control agrees on the break they use before they compare anything. (2) **FOUND AND FIXED - a latent T-351 bug, the cloud review's `ct_chain` suspicion (rv-engine-2 section 5) turned out REAL**: the single-side event walk did not reset its ct shortcut (`ct_chain`, "the override decision is static between basket mutations") after a drain, although a drain is a basket mutation that does not end the interval and can flip the ct override (tp_type tp_avg with a negative tier correction: a drain from eight knees to three turns profit_on_tp from negative to positive). The reference re-decides at its next ct deadline and puts the take back on the tier average, the walk kept the breakeven line two pips further out, so a bounce between the two lines closed the basket in the reference only (or under another reason, ct_noloss against tp). Adversarial grid built from the engine's own state, 75 scenarios: WITHOUT the reset 60 diverge slow vs fast, WITH it 0 - for the risk-off drain and for the T-351 AGE arm on the PRE-CHANGE tree (60 of 75 as well). It needs a drain in the MIDDLE of an interval, i.e. a time-driven trigger (a risk-off window start, the T-351 age deadline); the T-351 depth arm drains right after an add and never met it, which is why 86 random-tape probes on both trees agreed. The reset (`ct_chain = False` in the drain branch of the walk, tick_core_fast.py) is therefore the one place where this change alters T-351 - to the reference's behaviour, only in that corner and only for a tier take that can go negative with the ct timer on; configs with tp_type tp_level_without_loss (every champion) are untouched. Pinned by test_a_mid_interval_drain_makes_the_next_ct_deadline_a_genuine_evaluation; T-351 age-arm cards computed on the single-side fast driver in that corner are suspect - not enumerated. (3) **FOUND AND NOT FIXED (second commit) - the stale "Invalid stops" fallback after any whole-side close other than F**: `_tp_invalid_stage` / `_suppress_reopen_once` survive `_close_all` and basket birth. Measured on the review's scene with no risk-off lever: the DEPTH close (close_basket_at_level) closes on the very tick of the add that arms the fallback, so the next basket's first knee is force-closed two ticks after its birth and the single-side fast walk parts from the reference - SYSTEMATIC wherever the add that reaches the depth knee arms the fallback; the AGE close behaves the same on a coincidence (the single-side fast walk does not execute it at all); the money close, the daily forced close and the guards' close-all end a basket the same way. The cure is one node (reset both fields at basket birth or in `_close_all`) and moves every card in that coincidence - the owner's decision, no registry task exists yet. **T-523 (04.10.2026, dw-01 review) CLOSED THREE OF THE HOLES OF THIS ROW AND LEFT ONE**: (a) the registry task is T-515 (whole-side closes) and it stays open; the PARTIAL close - the drain of mode H and of T-351 - had the same hole and is fixed there (R3, one node, `_maybe_partial_exit`, see the survivors' row below); (b) item 1 above (the single-side parting under a break window with the op_stop ladder) is the idle re-alignment of R1 on every generator tried in T-523 - see its own row, which stays open; (c) the fast INTERLEAVED driver let the countdown of the fallback run late (R2, `_SideWalk.candidate` now visits every tick of it); (d) a stored card of a lever config is reusable only if its payload carries `riskoff_stats` (R4: `study._resume_refusal`, `freshness.find_reusable_result`; the lab scripts with their own fingerprint compares - config_ab, t190_step_wf, v2_champion_judge - do NOT ask it yet). NOT closed: the fallback's forced close dropped by a trade break (its own row, UNVERIFIED, T-523) |
| **WARNING UNVERIFIED (T-514): BATCH MARKET CLOSE OF A WHOLE SIDE (mode F) OR OF SEVERAL KNEES (mode H) AT ONE TICK PRICE** | - (no EA performs it: Setka closes a basket whole on its own take or not at all, so no MT5 Tester agent log of this behaviour exists or can exist) | `_maybe_riskoff_flatten` -> `_close_all`; `_maybe_riskoff_drain` -> `_force_close_order` x n (tick_core.py) | **WARNING UNVERIFIED - OWNER T-514** | UNVERIFIED (T-514). The flatten closes ALL positions of a side, and the drain n positions, at ONE tick's market price in one instant, and the engine assumes every one of them executes there. Stops-level and freeze-level distance, requotes, a partial fill of the batch, a no-money refusal and a re-quoted second leg are NOT modeled and NOT observed. Per CLAUDE.md's standing principle this is recorded as UNVERIFIED, not as "microscopic": a lever that fires on a tail event (the gate is meant to be on exactly when the market is fast) is the case in which a batch close is LEAST likely to fill at one price. The nearest evidence is the ordinary `_close_all` / `_force_close_order` paths this reuses, whose rejection classes were swept in #107 and are as unobserved here as for the depth close, the money close and the T-351 drain. The venue gate that IS modeled is the trade break (`riskoff_market_closed`) |
| **WARNING UNVERIFIED (T-514): THE SURVIVORS' TAKE AFTER A DRAIN (modify_position_tp)** | `set_tp` / OrderModify on the basket's positions (logic_handler.mqh); the real order-attached TPs | `_force_close_order` bumps `_basket_ver`, the virtual TP line is recomputed for the survivors at the same instant and crossed on the next tick | **WARNING UNVERIFIED - OWNER T-514** | UNVERIFIED (T-514). After a drain the weighted average and the take line of the surviving ladder move, and the engine re-derives its VIRTUAL line at once; in the real order book the per-position TPs would have to be re-modified for the survivors (modify_position_tp), at a stops-level distance from the market that NO engine models for this path, and with the "Invalid stops" rejection class (task #105, T-107) that the add-level path already shows on GBPJPY. The survivors also keep the tier take untouched (the T-351 post-exit take factor is deliberately NOT engaged by a risk-off drain), so whether a real EA-side take would sit where the engine puts it is not known. Nothing observed, nothing verifiable by construction (no EA drains a ladder). **T-523 (04.10.2026, R3 of the dw-01 review) - THE DRAIN ALSO ENDS THE "Invalid stops" COUNTDOWN OF THE OLD TAKE (CONTRACT CHOSEN, UNVERIFIED, OWNER T-523)**: `_maybe_partial_exit` - the one node of the T-351 drain and of mode H - resets `_tp_invalid_stage` and `_suppress_reopen_once` after a drain that fired, as the flatten does. Before it, the countdown an add had armed (a negative level-1 correction does that on deep adds) ran on after a drain that fired in its middle and force-closed the survivors one tick later at market, booked as "tp" - on the review's scene -11.6 against -1.96 for survivors that were never near their own take. The alternative contract, "re-decide the survivors' take" (arm a fresh countdown when their new take is itself past the market, as an add does), was rejected: the drain sits BEFORE `_tp_and_hit` in the tick and `_settle_after_mutation` AFTER it, so an arm made at the drain would be consumed by that very tick's `_tp_and_hit` and the forced close would land one tick earlier than an add-armed one - a cadence nobody measured. A survivor take that is itself already past the market therefore closes through the ordinary compare on the drain tick, with no two-tick countdown; that, and the modify rejection a real implementation would meet, stay UNVERIFIED here |
| **WARNING UNVERIFIED (T-514): EQUITY TIMING OF DRAINED CHUNKS AND OF THE FLATTEN TICK - TWO ONE-SIDED ACCOUNTING BIASES, NOT FIXED** | - (an artefact of how the engine books chunks and cycles, not of any broker behaviour) | engine/equity.py:55-73 and :251-292 (`active_balance` from `run_ledger(closed cycles)`), engine/stop_out.py `_realized_balance_curve` :127-163, tick_core.py `_step_tick` (the floating point of a tick is recorded BEFORE the tick's action) | **WARNING UNVERIFIED - OWNER T-514** | UNVERIFIED (T-514), measured by reading, NOT corrected: the engine exposes `riskoff_stats.events` so the lab can correct them, and changes neither instrument. (1) A DRAINED CHUNK enters the equity BALANCE only at its cycle's CLOSE (a chunk is folded into `_fuse_realized` and reaches `GridCycleResult.profit` at the close; CORE_LOG T-501 item 2 records the same debt for T-351), while the floating curve drops the knee at the drain tick - so from the drain to the close the equity stream is OVERSTATED by the chunk's realized LOSS (optimistic: the equity floor, the drawdown metrics and the stop-out detector all read it). A cycle still open at the end of the data never books the chunk into the balance at all. (2) A FLATTEN tick records its floating BEFORE the close (the reference loop appends a tick's floating before acting on it, and every fast path mirrors that) while the cycle's close_time is that same tick, so the closing tick's equity carries the loss TWICE - once in the pre-close floating and once in the balance the cycle record raises at that tick (`ffill_indices` is left-inclusive); the next tick is right. Pessimistic, one tick wide, but the equity FLOOR is a single-tick minimum. By the same mechanism a TP close double counts its profit on its own tick, with the opposite sign (read, not measured here). The two biases pull in opposite directions and are not of the same size: a lab that judges a lever by the floor needs the per-event times and pnls (`events`) to re-book a chunk at its drain instant and to drop the flatten tick's double count. **THE MONEY OF AN H OR AN F ARM IS READ THROUGH THE EVENTS (second commit, from the review)**: the worker's own metrics and hourly_curves are built from the cycle list and the floating curve and carry both biases - optimistic for H, pessimistic for F by one tick - so any income/floor read off the worker's equity stream flatters an H arm and penalises an F arm |
| **WARNING UNVERIFIED (T-514): THE SLOW AND THE FAST SINGLE-SIDE ENGINE PART UNDER A TRADE-BREAK WINDOW WITH THE op_stop GAP LADDER, LEVER OFF (PRE-EXISTING)** | - (an engine-internal parity gap: the real EA has one code path; found by the T-514 fuzz, and present on the pre-change tree b1b23b24) | the shared `_pending_mode_step` (tick_core.py) against the fast single-side skip, `_pending_skip_candidate` and `_pending_fast_forward` (tick_core_fast.py) | **WARNING UNVERIFIED - OWNER T-523 (was T-514)** | **T-523 (04.10.2026) - OWNER MOVED HERE; THE MEASUREMENTS DO NOT SUPPORT "A SEPARATE MECHANISM", AND THE ROW STAYS OPEN**: the dw-01 review found (R1) that the fast single-side walk never visits the op_stop idle re-alignment (`_maybe_align_on_idle`), and T-523 fixed it (`_idle_align_due`, `_pending_skip_candidate`). The T-523 ticket records a count that calls this row a different mechanism ("op_stop plus a five-minute break, 17 of 24 seeds") - NOT reproduced: (1) the review's own fuzz harness, lever OFF, seeds 600-1199, 275 of the 600 tapes with a trade break (0, 5), (250, 300) or (120, 150): the slow and the fast single-side engine parted on 41 of 600 seeds before the fix (op_stop with a break 20 of 88, op_stop without 21 of 110, the other gap controls 0 of 402) and on 0 of 600 after it; (2) 24 of those seeds forced to op_stop plus the five-minute break (0, 5): 5 before, 0 after, 0 with the alignment stubbed; (3) 300 random tapes with the two windows of this row, (30, 90) and (600, 660): 36 before, 0 after, 0 with the alignment stubbed (35 before without any window). The splits attributed to the break are therefore the splits of R1 on every generator tried here, and they are gone. WHAT STAYS OPEN: the 221-seed set of this row (seeds 45, 60, 91, 118, 207) and the 24 seeds of the ticket are not in the repository and were NOT re-run on the fixed tree - that re-run is the one check that settles it, owner T-523. UNVERIFIED (T-514), recorded because CLAUDE.md wants an owner on every such gap. Found by the fuzz of the risk-off lever (221 seeds: OU tapes with gap shocks, trade-break windows, swap and commission): with the lever OFF, `TickGridEngine` and `VectorizedTickGridEngine` part on 5 seeds of 221 (45, 60, 91, 118, 207) when `gap_control = "op_stop"` (the pending ladder) meets `trade_closed_windows = [(30, 90), (600, 660)]`; seed 91 also parts in the interleaved pair. Every one reproduces on the pristine pre-change tree b1b23b24 - the lever did not cause it. Seed 45 as the example: a basket closing at 02:03:50 with 9 levels (slow) against 02:04:20 with 10 levels (fast). Bisected on seed 45 and no further: it vanishes with gap_control = "no_gap", with the break windows removed, and with the window (600, 660) alone; the window (30, 90) alone reproduces it; the ct timer and the costs make no difference; the gate_denials counts are EQUAL on both sides (add_market_closed 620 each), so both engines refuse the same ticks and part on what they do with the ladder meanwhile. UNVERIFIED which branch, and NOT known which engine is right: no real MT5 Tester log of a gap ladder meeting a trade break is compared here. EXPOSURE: a card computed on the fast single-side driver with op_stop and a trade-break window (an FX symbol with a daily break and a gap ladder) is a candidate - not enumerated. The lever's own break tests (tests/test_t514_riskoff.py) assert that the OFF control agrees on the break they use BEFORE they compare anything, and use windows that never parted (the daily (0, 5) of the OFF dump and the (250, 300) of the break scene) |
| **WARNING UNVERIFIED (T-523): THE "Invalid stops" FALLBACK'S FORCED CLOSE IS A ONE-SHOT EVENT IN THE MODEL, AND A TRADE BREAK DROPS IT - THE EA REPEATS IT ON EVERY TICK** | logic_handler.mqh:100-116 (tick_handler, the close-module branch): `if ( !close_all_lvls ( ) ) { log MODULE_CLOSE_ERROR; _close_orders.reset(); return; }` - a refused close re-arms the zero-second timer, so the close is retried on EVERY following tick until the venue accepts it, whatever the price did meanwhile | `_tp_and_hit` (tick_core.py: the stage 1 -> 0 transition hands the forced close over ONCE as `hit`, clears the stage and sets `_suppress_reopen_once`) and the two blocks `if hit_tp and self._trade_session_closed(time): self._deny("tp_market_closed"); hit_tp = False` in `_pending_mode_step` and in `_step_tick` (found at :3671 and :4064 before T-523) | **WARNING UNVERIFIED - OWNER T-523** | UNVERIFIED (T-523, 04.10.2026), found by the cloud review dw-01 and confirmed by reading the code: when the countdown ends INSIDE the symbol's trade break the engine REFUSES the forced close (gate_denials key `tp_market_closed`, the same venue rejection as an ordinary take) and the event is GONE - the stage is already 0, so from the next tick on the basket is judged by the ORDINARY compare of price against the take line, not by "the timer elapsed, close". Consequences, none of them measured: (1) the usual case - the take of an invalid-stops add sits past the market and is still crossed on the first in-session tick - the ordinary compare closes the basket on that tick as well, the same tick and the same price class as the EA's retry; (2) if the price retreated behind the take line during the break, the EA closes at market and the engine keeps the basket open; (3) `_suppress_reopen_once` stays True, stranded, and is consumed by the NEXT take close of that side, whichever it is: after case (1) that is the late fallback close itself (its same-tick reopen is then suppressed, as the EA's fallback does), after case (2) an unrelated later close whose same-tick reopen is suppressed wrongly. The flatten clears the flag since the second T-514 commit and the drain since T-523 (R3); both are pinned (tests/test_t514_riskoff.py, tests/test_t523_core_review.py); the depth, age, money, daily and guard closes do not (T-515). T-515 lists only the closes of a WHOLE side that leave the countdown armed; the PARTIAL close (the drain) shared that hole until T-523 and is closed there; this break hole is the OTHER half of the same machine and neither task covers it. NOT FIXED on purpose: a retry-every-tick close is a different model (a forced close that outlives the stage), it moves every card in which a fallback met a break, and no real MT5 Tester log of a fallback meeting a trade break is compared here. EXPOSURE: a card whose adds arm the fallback AND whose basket meets a break inside the two-tick countdown (the FX daily break (0, 5), a weekend open) - not enumerated |
| **WARNING UNVERIFIED (T-600, T-515 residual): AFTER A CLOSE THAT IS NOT THE FALLBACK'S OWN THE EA'S ARMED CLOSE TIMER SURVIVES AND FIRES ONE TICK LATER AGAINST AN EMPTY SIDE; THE CLONE RESETS THE COUNTDOWN WITH THE BASKET** | logic_handler.mqh:100-116 (the close-module branch: `_close_orders.is_elapsed()` then `close_all_lvls()`, which returns true at lvl 0, :263-266, then `return` before any first-order flow) and `reset_vars()` (:1200-1206), which does not touch `_close_orders`; entry_point.mqh:389-392 (`reset_states` disposes it when the market is closed) | `_close_all` and `_open_first_order` (tick_core.py; the live twin's own copies in engine_live.py): `self._tp_invalid_stage = 0` | **WARNING UNVERIFIED - OWNER T-600** | UNVERIFIED (T-600, 18.10.2026), found by the independent critic of the T-515 fix and confirmed by reading logic_handler.mqh: the T-515 comment first claimed the EA disposes its timer with the basket; it does not. In the EA an account guard (or a depth, age, money, daily close) that lands between the arming add and the fire leaves the timer armed, it fires on the NEXT tick against the empty side (nothing to close, the side returns early that tick: ONE skipped tick, the next basket is never closed by it). The clone ends the countdown with the basket (`_close_all`) or at the next birth (`_open_first_order`, for the endings through `_close_remnant_cycle`) and does not skip the tick, so it may reopen one tick earlier than the EA. Both agree on the load-bearing fact: the NEXT basket's knee 1 is not force-closed. Needs a guard or a depth close to land exactly on the stage-1 tick; not measured; no Tester log. Owner of the verification: T-600 (with T-243). |
| **NO TESTER COUNTERPART - CARRY-OVER: a run may START from another run's open baskets (T-221 п.1, 07.09.2026)** | - (the MT5 Strategy Tester has no initial-state input at all: every pass begins with a flat account and a fresh EA attach, and there is no way to hand it a position book) | `engine/basket_state.py` (export_side_state / apply_side_state, JSON); the resume branches in `tick_core._prepare_run`, `tick_core_fast.run` and `run_interleaved_fast`; `--initial-state` / `--export-final-state` on loadtest/supervisor_worker.py | **NEVOD-ONLY - an input the tester cannot be given. Does NOT affect a run that does not use it** | Why it exists: every walk-forward fold starts flat, and after the grace tail whatever is still open is liquidated at market (report.py's net_profit_liquidation) and charged to its BIRTH month (compute_sub_periods) - a live account carries its baskets across the boundary instead, both the burden and the resolution. The state is per side: open orders (lvl, price, lot, open_time, fuse bracket, open_contract_size, ticket), op_stop pending rungs, the cycle/fuse bookkeeping, ct/decay/spread/vol timers, realized+swap+commission totals, the account-guard latches, and the bridge_replay cursor's ACCUMULATED position (index plus the 7 override values - a fresh cursor landing on a trending kill-switch row would otherwise drop the geometry, see ScheduleCursor.seed). Orders are rebuilt through the LIVE layer's own cold-adoption path (live/reconcile.adopt_position, matrix A14), not a second one, so a backtest can also be seeded from a real broker book. **Same anchor discipline as a checkpoint**: schedule rows are warmup-dependent, so `meta.schedule_date_from` rides in the file and supervisor_worker rebuilds bars from it. **PROVEN to the cent**, end to end through supervisor_worker's CLI and separately on EACH driver (`--direction both` and `--interleaved`), which return the same figures: EURUSD 2025-01-01..2025-03-01 with the determinism reference config, grace 0 - continuous net_profit 231.16 / 60 closed cycles against 131.00 (Jan) + 100.16 (Feb) = 231.16 (difference 0.0000000000) / 36 + 24 = 60, closed-cycle set identical field for field, and the exported final state identical to the continuous run's (long lvl 1..4 at 1.05207 / 1.04807 / 1.04376 / 1.03925, short flat). The same February started FLAT gives 80.26 / 23 - the carry is worth +19.90 and one cycle here, i.e. it is not a no-op. **Bit-identical when unused**: determinism gate 677.83 / 505.31 / 1.3414 / 1.128 / 600.8892 / 3.704 / 183 trades / stopped_out False on the 14 984 349-tick tape. **NOT a broker-side question**: nothing is sent anywhere at a carry-over boundary - the boundary is an artefact of how the backtest is sliced, so there is no rejection class to verify. What IS suppressed at such a boundary is `_finish_run`'s end_of_test remnant close (it models the end of the ACCOUNT's life and would delete a live op_stop ladder the next fold must inherit) - `_carry_over_boundary`, set only when the caller asks for an export |
| **WARNING UNVERIFIED (T-600 E7): THE PER-SIDE HISTORY ROUTE HAS NO MONEY GATE BY DEFAULT, THE INTERLEAVED DRIVER HAS THE FREE-MARGIN GATE** | the EA refuses an order its free margin cannot carry (the margin check of open_lvl_handler; the port of it was fitted to 9047 probe lines of one XAUUSD day, see the free_check row above) | `enable_free_margin_check` is an opt-in on the per-side route (supervisor_worker.py:778-780) and off in the history runs (deposit 1e7); `TickGridEngine._free_margin_fn` is wired by `_make_interleaved_account` (tick_core.py); run_fixed_pass refuses the interleaved driver on the farm (:147-148), so which gate the farm's remote worker takes is not established here | **WARNING UNVERIFIED - OWNER T-600** | UNVERIFIED (T-600 E7, 18.10.2026), core-digger round 2 (B4): a knee of 1.5-5 lot can be refused by the gate on the interleaved driver and never on the per-side history route, so the same config on the same ticks can differ between the two routes only through money. Latent for the lab's history runs (deposit 1e7: the gate does not bind), live for a tight deposit. Verified once on XAUUSD for the interleaved gate only. Owner of the verification: T-600. |

## 6. Costs

| EA feature | Where | Python | Status | Note |
|---|---|---|---|---|
| Swap (buy −10 / sell +2.85 points/day, ×3 on the Wednesday night) | the tester itself off the symbol spec — ALWAYS active | costs.py | **✅ (solved 09.07, task #13)** | THE NIGHT CALENDAR was solved from 6 real a49bc09e cycles (decomposition against the agent log's fills): rollovers ONLY on trading midnights (Sat/Sun do NOT exist — the old port counted every calendar day: a Thu→Mon cycle got 4 nights instead of 2 = −$1.20 on a 6-knee cycle, the main per-cycle drift source); the triple on Thu 00:00 (= the Wednesday night, swap_rollover3days=Wednesday ✓). Rates: long −10 (solved −9.97..−9.99, spec ✓); short **+2.85±0.03** (three independent cycles) against the spec's +2.5 — the tester provably charges 2.85, the model follows the solved value (the commission precedent of 08.07). The 00:00 rollover hour confirmed (a TP move at 00:17 past midnight). After the fix all 70 BUY cycles of a49bc09e are within ±$0.5 |
| Commission (0.001% of notional per deal) | the tester | costs.py | ✅ | the demo tester DOES charge (proven 08.07 via no-loss TPs); the comparison recipe has commission ON (both legs in realized + the entry leg in the TP line) |
| Spread | real tick bid/ask | the same ticks from the cache | ✅ | bitwise the same data (checked 07.07); pad_spread exists, unused |

## 7. Supervisor/bridge

| Feature | MQL | Python | Status |
|---|---|---|---|
| 5-field override + SUP_MIN/MAX clamps | bridge_apply.mqh | schedule.py + clamp_supervisor_fields | ✅ |
| Partial update (a missing field does not reset) | bridge_apply | schedule._apply (chain) | ✅ |
| open_positions / open_first_order master switches | bridge_apply | settings + gates | ✅ |
| The schedule = the engine's interval boundaries (nothing is skipped) | bridge_replay per tick | _schedule_change_idx (fast) | ✅ |
| **Row application timing: AFTER the tick's trading logic** (api::process in post_tick_handler → a row with time T first TRADES one tick after the first tick ≥ T; the run's very first tick is on the input defaults) | entry_point.mqh OnTick: tick_handler → post_tick_handler → bridge_replay::process | tick_core shifts schedule_idx_per_tick by 1; tick_core_fast _sync_schedule(prev processed) + _schedule_change_idx(+1) | ✅ (fixed 08.07) | dda15b8f's root: py opened #1 on the hour's first tick at 09:00 (1.09857), the real — on the second (1.09853); +0.4p cascading through 15 knees → TP 4p higher → $890. After the fix, per-order match to the second (see #23) |

### 7.0.1 The EA REFUSES an override while a ladder order is being retried
### after a broker rejection — UNVERIFIED, owned by task T-261

The EA gates every bridge override behind `can_update_params()`
(logic/bridge/bridge_apply.mqh:34 -> logic/logic_handler.mqh:1228-1231). It is
false in two states: a close is scheduled, and — the interesting one — a
pending ladder order was REJECTED by the broker and stands on retry
(`_last_not_open_order_stop`, set only on a failed `order_operation_process`,
logic/logic_handler.mqh:447). Python models the retry state itself
(python_bridge/engine/tick_core.py:2504-2537) but applies a schedule row
UNCONDITIONALLY (tick_core.py:3202-3207): there is no analogue of
`can_update_params` in either engine.

Why this is not a detail: the lock closes exactly in the conditions where an
adaptive schedule would most want to change something — a deep basket, tight
margin, knees being rejected. In that regime the Python run keeps re-tuning
while the real EA would hold the last accepted parameters. No agent log has
ever been checked for it, which is why this is UNVERIFIED and not a measured
gap. Owner: T-261 (found 2026-09-08 while scoping T-260).

## 7.1 Static mode vs. adaptive/schedule mode (task #62/#96, 2026-07-18)

### 7.1.1 TradeBuy/TradeSell leaked the tape's FIRST order on the adaptive
### path - FIXED 2026-09-17 (T-274), EA-verified by SOURCES ONLY

**What it was.** `trade_buy`/`trade_sell` were applied in
`static_engine_settings()` only (task #105, 2026-07-19, deliberately: a
from-scratch campaign config has no `.set` to respect, and the adaptive path
kept `EngineSettings`' own `open_positions=True`). On the adaptive path the
switch therefore reached the engine ONLY through schedule rows
(`policy.py:117`), and by this file's own rule the run's very first tick
executes on the INPUT DEFAULTS before the schedule cursor catches up
(`engine/schedule.py`, `tick_core.py` `_head_idx = -1`). A one-tick window.

**Measured cost**: 28 cards out of 28 - 11 symbols, books robo and cent,
with and without the spread pad - carried EXACTLY ONE cycle of the
switched-off side, always the tape's first (open_time equal to the first
tick of the symbol's own tape), always `levels=1` because
`_can_add_level` cuts the adds from tick two. Three of them hung for
7-11 months: EURUSD to 2023-01-11 (-19.40, 53.9 lot-hours), USDJPY to
2023-01-13 (-36.24, 54.3), GBPUSD to 2023-05-05 (-11.90, 81.2).

**The real EA has no such window**: `defines_create()` assigns
`result.open_positions = is_buy ? TradeBuy : TradeSell`
(`logic/defines.mqh:846`), and it is called from `OnInit`
(`logic/entry_point.mqh:107,109` and `:171,173`) - before tick one.

**Fix**: `base_engine_settings()` now passes
`open_positions=(self.trade_buy if side == "buy" else self.trade_sell)`
(`python_bridge/config.py`). Bit-identical for every config that leaves the
switches alone - both default to True, which is `EngineSettings`' own
default, so the settings object matches field for field. Determinism gate
after the fix: 677.83 / 505.31 / 1.3414 / 1.128 / 600.8892 / 3.704 /
183 trades / stopped_out False, all eight unchanged.

**⚠ UNVERIFIED, owned by T-243**: the EA's behaviour here is read from
`logic/defines.mqh` and `logic/entry_point.mqh`, NOT from a real MT5 Tester
agent log - the tester is a bare reinstall with no `tester_control` channel
(T-243). The claim "zero orders on the switched-off side in real MT5" is a
source reading, not a measurement.

**⚠ UNVERIFIED, owned by T-274**: the leaked order was a single level that
in three cases stayed open for months. Broker-side validation of such a
position (margin calls, stop-level distance on its TP, no-money refusals)
was never modeled for it and never observed.


Two structurally distinct, both legitimate execution modes exist. Which
one a leg is built in determines how it can honestly be verified against
real MT5 - conflating them is exactly the bug this section documents.

- **Static / MT5-identical**: `build_legs_from_configs()`/`run_one_trial()`
  called with `static_mode=True`. NO schedule is attached at all -
  `precompute_backtest_overrides.build_schedule_rows()` and
  `policy.build_overrides()` are never invoked. Engines run on
  `SupervisorConfig.static_engine_settings()` - the config's own
  `*_base_pips_{side}`/`*_base_{side}` fields taken directly, exactly as a
  hand-crafted `.set` with those numbers would specify them. Verifiable
  cheaply and directly against a real MT5 dispatch of the equivalent
  exported `.set` (`scripts/verify_set.py`'s pre-existing pattern - no
  replay needed). `search_space.setka_incompatibility_reasons()` is the
  single canonical "is this config genuinely static" check (use_adx_gate/
  use_probe off AND vol_ratio_min==vol_ratio_max==1.0); the catalog's
  `mt5_compatible` column/`GET .../compat` endpoint/`.set` export gate all
  call it.
- **Adaptive / Nevod-enhanced**: a schedule IS attached - `policy.py::
  build_overrides()` runs per bar, applying an ATR-driven `vol_ratio`
  rescaling of grid_step/take_proffit/multi_lots_factor (§7's own rows
  above) and/or the ADX trend kill-switch and/or probe-depth cutting. A
  genuinely different strategy from any static `.set` - **NOT** verifiable
  by comparing against a plain `.set` dispatch. The only honest
  verification path is `SupervisorReplayEnabled` + `bridge_replay.mqh`
  (wired end-to-end via `optimize_supervisor_config.py`), which makes the
  real EA run the *same* per-bar schedule, not a raw `.set` comparison.

**THE ADAPTIVE PATH ALSO DEPENDS ON THE EA'S INPUTS, and that was missed for
a month (T-041, 2026-08-15).** "The schedule supplies the five dynamic fields"
is only true while a schedule row is in effect, and two stretches exist where
none is: the run's first tick (`bridge_replay::process()` is called from
post_tick_handler, AFTER the tick's trading logic) and any stretch where the
cursor has only landed on trending kill-switch rows, which omit all five
(`policy.build_overrides`' early return). In those stretches the EA trades its
own `S_/B_ GridStep / TakeProffit / Mult / MultStop / MaxLotCoef`. The harness
did not emit them, and the assumption that an un-emitted input leaves the EA's
SHIPPED default was measured and is FALSE - the Tester Settings tab keeps THE
PREVIOUS PASS's values, so the fallback was order-dependent on run history. A
gold config with step 144/237 was observed booting on EURUSD leftovers
(GridStep=22, TakeProffit=21/22) in the storm-window pass of 2026-08-14.
`config.per_side_tester_inputs()` now emits all five and
`base_engine_settings()` gives python the same numbers, so the fallback is the
config's own calm-market baseline on both sides instead of two accidents.
Verify before trusting any comparison: `scripts/t041_smoke.py --no-dispatch`
reads the last pass's input dump straight out of the agent log.

**The incident this closes**: `use_adx_gate=False` was long assumed to be
"the" MT5-compatibility switch (policy.py's own comment at the
kill-switch branch says otherwise, but nothing cross-referenced it) -
`vol_ratio_min`/`vol_ratio_max` default to (0.5, 3.0), a real, always-on
rescaling range, completely independent of `use_adx_gate`. A live GBPJPY
A/B that looked "MT5-compatible" under the old (incomplete) check
diverged from a real MT5 dispatch by -95% (closed-cycle) / -205%
(liquidation) - collapsed to -0.69%/-1.58% (inside this project's own
established ±2% parity band) once genuinely run in static mode instead.
Full incident writeup: CORE_LOG.md, 2026-07-18 entries.

## The measured decomposition of the residual gap (experiment 2026-07-07,
f0dca765, full window, filter off on both sides, MT5 = +$678.46)

| Python combination | Profit | Dev. from MT5 |
|---|---|---|
| costs OFF, delay 50–200ms (the campaign mode until then) | +719.27 | **+6.0%** |
| costs OFF, delay 0 | +689.13 | +1.6% |
| costs ON (swap+commission), delay 0 | +662.25 | −2.4% |
| **swap ON, commission OFF, delay 0** | **+670.30** | **−1.2% (best)** |

Contribution conclusions (this config, 8 months, flat 0.01 lots):
1. **The 50–200ms delay: ~$30 (4.2%)** — the largest single contributor.
   The tester has no delay. For tester A/B delay=0 is MANDATORY; keep
   the delay for live-trading estimates.
2. **Swap: ~$27** — the tester always charges it. Enable SwapSettings
   for A/B.
3. **Commission: ~$8** — the 07.07 conclusion "the demo tester does NOT
   charge" was REFUTED on 08.07 (three real no-loss TPs solve only with
   the entry-leg commission): the tester DOES charge 0.001%/deal → the
   A/B recipe has commission ON. The 07.07 costs-ON undershoot was
   explained by other, later-found bugs.
4. The −1.2% residue (~$8) is unattributed: candidates — swap
   magnitude/rollover-hour precision (ROLLOVER_HOUR=00:00 was later
   confirmed), TP execution price, entry micro-differences. Acceptable
   for a risk gate.

THE CONTROL COMPARISON RECIPE (target ~1%): Python with
ExecutionDelayModel(0,0), SwapSettings() on, CommissionSettings() on
(08.07: the tester provably charges commission), the candle filter off
on both sides (the default after 07.07), the same FinalGridDate/grace
period. Remember: campaign numbers (delay 50–200, costs off) carry
their OWN meaning — a conservative live-trading estimate, not a copy of
the tester.

## 8. Known caveats folded in from PARITY_SPECS.md (2026-07-15, file
## retired — its content is either done above or captured here)

### 8.1 tick_value (non-fixed pip value) — a LATENT gap outside EURUSD-
### class pairs, not yet closed
From the Setka v1.54 changelog: the bot refreshes tickvalue at least
hourly, "in trading the drawdown/stop control in money and %% will be
processed more precisely" (author's own note; re-tests of old sets NOT
required per the author).

Significance for THIS project's tests (EURUSD on a USD account): ZERO.
On this pair tick_value is FIXED: trade_tick_value_profit = $1.00/point/
lot == contract_size * point (checked against the live BrokerR-ECN
spec 2026-07-05). No re-tests needed — the author says the same for any
fixed-tickvalue pair.

WHERE THIS IS IMPLICITLY BAKED IN (a latent assumption, NOT a bug for
EURUSD, but a real limitation elsewhere):
- engine/take_profit.py, tp_level_without_loss: the EA formula divides
  $ by tick_value(); this port collapses that into /contract_size — the
  identity holds ONLY while tick_value == contract_size * point (profit
  currency == account currency). On JPY quotes, crosses, metals
  tick_value FLOATS with price — the collapse is wrong and the value
  changes DURING the run (the whole point of the v1.54 hourly refresh).
- All engine money math (profit = dPrice*contract*lot) yields the QUOTE
  currency, not USD, off *USD pairs.
- The money drawdown family (CloseAllOrders_ByProfitMoney/
  ByDrawdownMoney, BiteOrder, money stops) also converts $↔pips through
  tick_value.

**CLOSED for the verification path (2026-07-19 evening)**: no new engine
code was needed - run_portfolio()'s ConversionFeed (§8.3's verified
machinery: profit feed + separate margin feed, live re-marking of
native-contract engines, per-night swap rates) applied as a SINGLE-LEG
portfolio in scripts/flea_cycle_diff.py closes the whole residual: 8 of
9 GBPJPY cycles within ±$0.05 of real, whole month -0.10% (was +3.52%
static). Remaining known crumb: -$2.77 (0.37%) on the one 18-day/
22-level cycle - root-caused (2026-07-19 late session, NOT swap: the
swap model is exonerated by the 28-level BUY cycle matching to -$0.01
at a liquid close): the residual is the JPY->USD conversion rate at an
ILLIQUID Monday-open close instant, where the tester's internal
conversion tape implies ~155.43 while our USDJPY ticks say 154.82-154.91
and every GBPJPY/GBPUSD cross reading <=155.09 - see CORE_LOG.md. Rare
(needs a cross-pair cycle closing within the first dislocated seconds
after a weekend/holiday open) and bounded (~ rate dislocation x cycle
PnL). verify_set.py now uses the same single-leg portfolio conversion
path automatically for non-USD-quote symbols (--static-conversion for
A/B); CAMPAIGN paths (run_one_trial/fast engines) deliberately stay on
the static snapshot for speed - the paragraph below remains their
honest status (partially mitigated by costs.cross_currency_contract_
rate_at: window-start contract snapshot + per-rollover swap rates).

**MEASURED for the first time (2026-07-19, GBPJPY flea verification)**:
with every trading DECISION now cycle-exact vs real MT5 (§3.0.1), the
whole residual month gap - real $2857.24 vs python $2756.66, +3.52% -
is THIS approximation alone: `usd_per_unit_per_lot` was snapshotted from
tick_value at spec-FETCH time (2026-07-14, USDJPY≈162 → $616.43/unit/lot),
while the Jan-2025 backtest's true conversion floats with USDJPY 154-158
(→ $633-649). Re-converting each python cycle's profit at the actual
close-time USDJPY H1 rate reproduces real TO CENTS (306.33 vs 306.30,
1530.67 vs 1530.72, 753.21 vs 752.27...). Decision-safety note: on this
set the conversion never fed back into a decision (no margin/equity guard
came close to binding), but on a margin-critical JPY/CHF/CAD-quote set
the static rate CAN flip a guard/stop-out decision - the honest status
below stands, now with a number attached: expect ~±(profit-currency
drift over the window) systematic money error on any non-USD-quote
symbol until time-varying conversion is implemented.

**RE-MEASURED ACROSS ALL 24 CROSS SYMBOLS AND THREE WINDOWS (2026-08-19,
T-011) — AND "±3.5%" WAS UNDERSTATED BY UP TO SIX TIMES.** That figure was
one GBPJPY/Jan-2025 reading; the error is not a constant but a FUNCTION of
how far the traded window sits from the spec's fetch date (2026-07-10/14
for this cache). Money error = window_rate / spec_implied_rate - 1, i.e.
what the fast path reports against the truth; minus means the engine
UNDERSTATES profit, drawdown and everything the guards judge by. Tool,
re-runnable per symbol and window: `scripts/t011_cross_conversion_error.py`.

| window | GBPJPY | EURCHF | EURGBP | USDCAD | worst of 24 |
|---|---|---|---|---|---|
| 2025-01..06 | -8.60% | +6.49% | +4.04% | +0.25% | GBPAUD +10.97% |
| 2023-01..06 | **-17.98%** | +13.34% | +9.47% | -4.45% | GBPJPY -17.98% |
| 2022-07..12 | -13.21% | **+20.35%** | +15.77% | -5.75% | EURCHF +20.35% |

24 of the 59 cached symbols are non-USD-profit, so this is 41% of the
cache, not one exotic pair. Walk-forward folds run precisely on the older
windows where the error is largest. The CAD family is the mild case
(under 6%); JPY, CHF and the AUD/GBP crosses are the sharp one.

**Status: ACCEPTED EXPLICITLY, not silently.** The fast path stays static
(the accurate `conversion_mode="portfolio"` costs ~2.4x and is opt-in for
survivor verification, per the 2026-07-20 hybrid decision), but the
approximation is no longer mute: `supervisor_worker.run_one_trial` now
prints the spec's implied rate, its fetch date and the command to measure
the error, ONCE per worker, for cross symbols only. What this does NOT
license: comparing a cross-pair campaign's MONEY against a real MT5 pass,
or trusting a money guard's binding point on such a symbol — the static
rate can flip a guard decision, which the paragraph above already warned
about and these numbers now size.

STATUS (unchanged since 2026-07-08, not yet closed):
1. SymbolSpec carries trade_tick_size/trade_tick_value_profit. ✓ done.
2. The cheap honest guard — the engine REFUSES symbols where tick_value
   != contract_size * point until conversion is implemented (loud
   refusal instead of silent wrong-currency math) — superseded for
   portfolio runs by the portfolio ConversionFeed (native profit-currency
   units re-marked to USD continuously), but the sequential single-side
   path's guard status should be re-checked before ever trading a
   non-fixed-tickvalue symbol (JPY crosses, metals) through it.
3. NOT DONE: live-core-scope work (tick_value refresh at least hourly as
   v1.54 does + use in tp_level_without_loss and the money triggers) —
   only relevant once a non-fixed-tickvalue symbol is actually traded
   through this project for real, not just backtested on *USD pairs.

### 8.1.1 `--conversion-mode fast`: every deal at its own rate, the floor at every
### tick - UNVERIFIED against a real MT5 pass, owned by T-243 (fix: T-465, 2026-09-27)

**What fast is.** The campaign-speed answer to 8.1 (core #108 UPDATE 27): on the
`--interleaved` path the leg keeps its STATIC trade path - the engine trades and
books in spec-date USD units (`contract_size = usd_per_unit_per_lot`), and the
guards, the gates and the in-run balance all see those units - while the MONEY is
re-valued at the rates the broker settles at. The separate-sides path never
re-valued its cycles and still does not.

**What it got wrong until T-465**, measured on the EURCAD champion of T-463 (4
years, 132 207 688 ticks, 5728 trades) against every deal priced at its own USDCAD
rate:
1. SWAP CONVERTED TWICE. The engine already prices each rollover at that rollover's
   own rate (`_swap_rate_at`, 8.3 item 4); `reconvert_cycles_fast` then scaled the
   whole cycle, swap included, by the close rate over the static one: -112.82 on a
   swap bill of -4327.35.
2. THE CYCLE STILL OPEN AT THE END OF DATA was valued at its OPENING rate (its
   `close_time` is None, so the open time was looked up): +4.92.
3. ENTRY COMMISSION at the close deal's rate instead of the entry deal's: +0.20.
4. THE FLOOR mixed units: its balance came from the re-valued cycles, its floating
   from the static marks - 5756.36 on the farm's fast card.

**What it does now.**
- Cycles: while it realizes money the engine ALSO prices every chunk deal by deal
  (`TickGridEngine._deal_rate_value`, live only when the worker wires
  `engine._deal_rate_at`, a `costs.ContractRateFeed`): exit gross and exit
  commission at the close deal's contract, each entry commission at its entry
  deal's, swap exactly as the static profit carries it, costs rounded to cents
  AFTER the conversion. Bites, forced closes and fuse brackets are priced at their
  own instants (`_fuse_realized_deal`), the open tail at the end-of-data deal. The
  result rides on `GridCycleResult.profit_deal` and `reconvert_cycles_fast` adopts
  it. The static `profit`, `realized_total`, the guards and the gates never see the
  deal rate: the trade path is untouched.
- Floor and hourly curves: each side's floating is marked at the rate of EVERY TICK
  (`equity_metrics_streaming(long_factor=, short_factor=)`,
  `equity.hourly_floating_extremes_converted`; `margin_close` by one per-symbol
  factor at the hour's close instant). Per tick because a floor sits where the
  pair moves: EURCAD's (2024-11-22 11:14:41.999) is on a 45-pip USDCAD jump inside
  one hour (1.39756 at 11:00, 1.40209 at 11:14:41). With the SAME per-deal balance
  the day's opening rate puts that floor at 5775.61 and the hour's at 5774.41,
  against 5760.91 marked tick by tick.
- The card names its world: `payload["fast_conversion"]`.

**Rounding order: the engine follows the broker, and that moves the reference
number of 27.09 by 5.02.** The off-line probe the acceptance was written against
rounded each commission to cents in STATIC units and then converted the cents; the
broker - and the per-tick portfolio path of 8.3 - converts the deal's notional and
rounds the dollars (T-108). On EURCAD's small lots the two differ by roughly
(rate / static - 1) of the commission bill: -425.34 against -420.32 over the 20 102
commission legs of 10 051 closed orders. From the same run's per-deal records the
probe's rounding reproduces the
probe exactly (20894.94 closed, 5761.49 floor); the broker's rounding gives 20899.95
and 5760.91, and so does the card.

| EURCAD champion, T-463 passport flags + `--interleaved`, pad 0.0 | closed | tail | liquidation | floor | trades |
|---|---|---|---|---|---|
| static (identical before and after, every cycle and hourly point) | 20074.96 | -795.24 | 19279.72 | 5703.16 | 5728 |
| fast before T-465 (farm card run_catalog/T465_ONE_WORLD) | 20782.32 | -791.94 | 19990.38 | 5756.36 | 5728 |
| fast after T-465 (same trade path, every cycle = the broker-rounding model to 1e-13) | 20899.95 | -796.86 | 20103.09 | 5760.91 | 5728 |
| per-deal model, probe rounding (off-line, same run) | 20894.94 | -796.86 | 20098.07 | 5761.49 | - |
| per-deal model, broker rounding (off-line, same run) | 20899.95 | -796.86 | 20103.09 | 5760.91 | - |

**Still approximations, named:**
- The post-hoc stop-out detector keeps its per-DAY mark (UPDATE 37), and so does the
  liquidation value a truncation books at a breach: on a fast card the stop-out and
  the floor now mark the same floating at different granularities (at EURCAD's floor
  instant the two rates are 0.34% apart). Moving the detector to per tick changes
  stop-out timing on fast runs and wants its own before/after - not done here.
- `--conversion-mode fast` WITHOUT `--interleaved`: cycles and floor stay static
  while the stop-out mark is day-scaled (`_so_conv_scale`) - mixed units by UPDATE
  37's own rule. No caller in scripts/ runs that combination.
- A carry-over state written without `fuse_realized_deal` (any static run) that
  carries a nonzero fuse/bite remnant has no deal instants left to price it: that
  one cycle reports `profit_deal=None` and takes the old whole-cycle close-rate
  rescale (`engine/basket_state.py`).
- Deal gross is not rounded to cents - as in the static engine.

**Status: UNVERIFIED against a real MT5 pass - T-243 owns the recheck.** The rule
is the broker's settlement applied deal by deal, and its pieces are verified
separately (the bid/ask pick 8.3 item 3, the per-rollover swap 8.3 item 4, the cent
rounding of T-108); no tester pass of a cross pair has been compared since the MT5
tester became a bare reinstall without tester_control.

### 8.2 inc_lot (gap_control=1) — exact MQL formula reference
Implemented (row "inc_lot: gap-sized lot" in §4 above, ✅ 09.07, #8).
Reached ONLY under gap_control=inc_lot (calc_lot.mqh:158-178): under
op_stop, which every champion uses, get_for_gap_control is never called,
so GapLotKoef and GapLastOrderKoef are never read by the EA or by the
port (calc_lot.mqh:150-156; tick_core.py:751-756, :793-794; T-616.3).
The open question of the row in section 4 above is about that regime,
not about the champions.
Kept here as a durable reference to the exact source formula for future
correctness audits — extracted 2026-07-08 from calc_lot.mqh::
get_for_gap_control (lines 71-91), get_by_last_order case inc_lot (lines
158-179), calc_gap.mqh::is_gap. Defaults: GapLotKoef=0.5 (valid <=1),
GapLastOrderKoef=2.0 (>=0), GapMinPips=10, GapMinPercent=0 (used only
when GapMinPips==0).

```
is_gap(distance_p, step_p):
    if gap_min_pips != 0:  distance_p - step_p >= points(gap_min_pips)
    else:                  distance_p - step_p >= step_p/100 * gap_min_percent

get_for_gap_control(lvl, last_lot, last_price, price):
    step_p     = points(grid_step(lvl))          # this knee's tier step
    distance_p = |price - last_price|            # along the side's direction
    factor     = get_factor(lvl)                 # same tier mult as no_gap
    if NOT is_gap: return last_lot * factor      # no gap - business as usual
    gap_factor = factor * ((distance_p - step_p)/step_p) * gap_lot_koef
    result     = last_lot * (factor + gap_factor)
    cap        = last_lot * gap_last_order_koef
    return min(cap, result)
```

KEY (mult_type=calc_lot_type_last_order, the default): the knee's lot is
recomputed ITERATIVELY over the ACTUAL open_price of every open order (a
loop over neighbor pairs, then the final step from the last order to the
current price) — depends on real fill history, not theory. In
mult_type=min_order the inc_lot branch is COMMENTED OUT in the MQL (line
134) — lot = first_lot with no multiplier at all (bug-or-feature of the
original; reproduced as-is). NormalizeDouble(lot, lot_exp) is applied in
logic_handler.mqh:357 to the RESULT (matches this project's
_normalize_lot).

### 8.3 Portfolio ConversionFeed's 3 approximations — ALL 3 RESOLVED
### (2026-07-16, task #58)

Context: portfolio.py's module docstring documented 3 "research-grade"
approximations for a cross-currency leg's continuously re-marked
contract_size. Audited each on the user's explicit "no approximations,
tick-by-tick, N independent bots on one shared account" requirement:

1. **FIXED — entry commission at the close-time rate.** `order_cost_usd`'s
   two commission_usd() calls (entry deal at open_price, exit deal at
   close_price) both used the engine's CURRENT contract_size, so a
   long-lived cross-leg order's entry commission silently repriced itself
   every time the conversion feed moved before the order closed. Real
   brokers lock that dollar amount in at open time and never revisit it.
   Fix: `Order` gained `open_contract_size` (orders.py), snapshotted from
   `self.contract_size` at all 3 construction sites in tick_core.py
   (_open_first_order, _add_level, the pending-stop fill in
   _process_pending_fills). Every entry-leg commission call now reads it
   through the new `TickGridEngine._entry_contract_size(order)` helper —
   _basket_entries (the TP no-loss line), _accrued_open_costs (margin-gate
   accrual), _accumulate_cost_split (realized commission_paid telemetry),
   and order_cost_usd's own entry leg (all 5 call sites: _close_all,
   bite_worst_order, _force_close_order, _open_cycle_snapshot, the fuse-tp/
   sl close in _process_fuse_closes). Exit-leg commission and swap are
   UNCHANGED (correctly use the current/close-time rate — that IS how a
   broker settles the exit deal and accrues swap). Single-symbol runs are
   bit-identical: contract_size never moves there, so open_contract_size
   always equals contract_size (proven by the determinism gate staying
   exact). Regression: tests/test_portfolio.py::
   test_conversion_charges_entry_commission_at_the_open_time_rate.
   `costs.py`'s order_cost_usd() gained an optional `open_contract_size`
   kwarg (defaults to `contract_size` — every non-portfolio caller is
   unaffected).

2. **ALREADY CORRECT (docstring was stale) — floating_pnl_curve "lazy"
   evaluation.** Audited whether a leg's dense floating_pnl_curve
   (CurveBuffer) retroactively marks historical points at the final rate.
   It does not: `_apply_conversion(leg, i)` runs BEFORE `_step_tick(i)` for
   the SAME tick index in run_portfolio's merged event loop (portfolio.py),
   and `CurveBuffer.append` just stores whatever instantaneous value it's
   given — no batching, no replay. Each curve point is genuinely computed
   with THAT tick's own just-remarked contract_size. Corrected the
   docstring; added tests/test_portfolio.py::
   test_conversion_floating_curve_marks_each_tick_at_its_own_rate to lock
   this in (previously unverified, could have silently regressed).

3. **FIXED — the rate always marked at the conversion pair's BID,
   regardless of the position's own direction.** Could not be resolved by
   reading code (tick_value is a native platform computation, not exposed
   MQL5 source) — closed via a live probe instead, using MT5's own
   `order_calc_profit()` API (Python `MetaTrader5` package against the
   already-running BrokerR-ECN demo terminal, 2026-07-16). Method: for
   EURGBP (direct feed, GBPUSD) and EURJPY (inverse feed, USDJPY),
   compared `order_calc_profit(BUY/SELL, ..., open_price, close_price)`
   against the profit computed manually at the conversion pair's BID and
   ASK, for both a winning and a losing move on each side (8 calls total,
   large enough price deltas to clear MT5's 2-decimal rounding of the
   result). Finding: **not** a "sub-pip effect" as this doc previously
   guessed - a full, systematic bid/ask flip keyed on the ORIGINAL
   position's BUY/SELL direction (independent of whether the trade is
   winning or losing):
   ```
   direct feed  (e.g. GBPUSD for EURGBP's GBP profit): BUY -> ASK, SELL -> BID
   inverse feed (e.g. USDJPY for a JPY-profit leg):     BUY -> BID, SELL -> ASK
   ```
   i.e. `use_ask = is_buy XOR inverse`. Also checked `order_calc_margin()`
   the same way: margin is direction-INDEPENDENT (BUY and SELL returned
   the identical figure), so margin conversion was deliberately left on
   its pre-existing single shared rate - only PROFIT conversion needed the
   split.

   Fix (`portfolio.py`): `_prepare_conversion` now precomputes 3 per-leg-
   tick rate arrays instead of 1 - `_conv_rates_buy` (ASK for a direct
   feed, BID for inverse), `_conv_rates_sell` (the opposite pick), and
   `_conv_rates_margin` (unchanged formula, BID / 1÷BID). `_apply_conversion`
   marks `short_engine.contract_size` and `long_engine.contract_size`
   INDEPENDENTLY from their own arrays (previously both sides shared one
   `contract` value by construction). `margin_hedged` stays shared between
   the two sides, matching the margin-is-direction-independent finding.
   `_leg_hedged_used_margin`'s uncovered-volume term used to read
   `se.contract_size` unconditionally for whichever side held the bigger
   lot total - harmless before the split (the two were always kept in
   lockstep) but a real bug once they can diverge; fixed to price at
   whichever side (`se` or `le`) actually holds the uncovered volume.

   Regression: tests/test_portfolio.py's
   test_conversion_marks_profit_at_the_current_rate (BUY+direct->ASK),
   test_conversion_direct_feed_sell_uses_bid (SELL+direct->BID),
   test_conversion_inverse_feed (BUY+inverse->BID, unchanged from
   pre-fix), test_conversion_inverse_feed_sell_uses_ask (SELL+inverse->
   ASK) - all 4 combinations of the XOR rule locked in directly.
   tests/test_basket_builder.py's cross-leg integration test updated to
   match (was asserting the old always-BID numbers).

   STILL A KNOWN SIMPLIFICATION (pre-existing, wider than this fix):
   margin currency vs profit currency. Real MT5's margin currency is the
   traded symbol's BASE currency, profit currency is its QUOTE currency -
   they differ for every cross pair (EURGBP margins in EUR, pays profit in
   GBP). This project's `margin_hedged` has always defaulted to
   `contract_size` (tick_core.py's `__init__`), i.e. treated margin and
   profit currency as the same thing - a simplification that predates
   portfolio.py entirely, not something today's fix introduced or closed.
   Correctly converting margin would need a second, margin-currency-specific
   ConversionFeed per leg. Left open: margin only gates trade permission
   (doesn't distort reported profit), and BrokerR-ECN's own
   order_calc_margin BUY-vs-SELL check the same session showed sub-cent
   figures on a 1-lot EURGBP - low priority relative to the profit fix.

4. **FIXED (2026-07-16, task #60) - multi-night swap used one contract_size
   snapshot for an order's WHOLE holding period.** Found while auditing
   what else could share the entry-commission bug's staleness class:
   `swap_usd()` multiplies `lot * points_per_day * point_size *
   contract_size * nights` - `nights` is already a WEIGHTED sum over every
   individual rollover (`_rollover_weights()` in costs.py, Wednesday-night
   counts 3x), but the whole sum got priced at ONE `contract_size` (the
   caller's current/close-time value), so a multi-night cross-currency
   leg's already-settled nights silently repriced every time the
   conversion feed moved before the order closed - the same bug class as
   §8.3 item 1, one level deeper (per-holding-period instead of
   per-order). New `costs.py` function `swap_usd_by_night(open_time,
   close_time, lot, is_buy, point_size, rate_at, settings)` weights EACH
   rollover by `rate_at(rollover_timestamp)` individually.
   `TickGridEngine._swap_rate_at` (None by default - bit-identical to
   before) lets a caller wire a `Callable[[timestamp], float]`; the new
   `_swap_cost()` helper routes through it when set, replacing every
   direct `swap_usd()` call and threading `swap_rate_at=` through all 5
   `order_cost_usd()` call sites. `portfolio.py`'s `_make_swap_rate_at()`
   wires `short_engine`/`long_engine` independently, same BUY/SELL
   bid/ask direction rule as item 1 above, but querying the
   ConversionFeed directly at the exact rollover instant (a rollover
   rarely lands on a leg tick, unlike the profit fix which only needed
   the leg-tick-forward-filled arrays). Regression:
   `tests/test_costs.py::test_swap_usd_by_night_prices_each_rollover_at_its_own_rate`,
   `tests/test_portfolio.py::test_conversion_swap_prices_each_rollover_night_at_its_own_rate`.
   Single-symbol determinism gate stayed bit-exact (contract_size never
   moves there, so `_swap_rate_at` stays None and `_swap_cost()` takes the
   unchanged `swap_usd()` path).

### 8.4 MaxPairBlock / CurrencyBlock cross-leg gating — UNVERIFIED, not
### modeled in run_portfolio() (found 2026-07-19, task #105 field audit)

Real EA (`logic_handler.mqh:833-867`): `is_max_pair_block()` counts
`layer_order::get_pair_count()` (distinct symbol/magic pairs with an open
position or pending order, ACROSS THE WHOLE ACCOUNT) and refuses a new
FIRST order once it reaches `MaxTradePairs`; `is_currency_block()` counts
how many currently-open pairs share the candidate order's base or profit
currency and refuses once that reaches `CurrencyBlock`. Both are part of
`is_can_open_first_order()`'s gate chain (§2) and are exactly the
"N bots, one shared balance" scenario `run_portfolio()` exists for.

Single-symbol path (`TickGridEngine`/`run_one_trial`, everything outside
`run_portfolio()`): genuinely inert by construction — only one symbol
ever trades in that simulation, so "block if too many pairs already
open" can never trip. `settings.py`'s own comment documents this
correctly for that path.

`run_portfolio()` path (`engine/portfolio.py`): NOT modeled — confirmed
by re-reading the driver, no cross-leg pair-count or currency-exposure
check exists anywhere in the merged event loop. The module's own
docstring (§"NOT modeled yet (deliberate v1 scope, see PLAN_CORE)")
already flagged this as known, not silently missing. `set_converter.py`'s
`_UNSUPPORTED_NONZERO` set warns ("MaxTradePairs=N is portfolio-level and
not simulated (single-pair lab)") on any nonzero value regardless of
WHICH path actually consumes the .set — accurate for the lab path,
understates the gap for a `run_portfolio()` caller.

Current real-world exposure: LOW but not zero. Старик's own 6-leg
MultiCur family (`sets/Setka и настройки/.../mt_11 - 1.43 - .../*MultiCur*.set`)
has `MaxTradePairs=0` and `CurrencyBlock=0` on every leg checked — both
gates disabled, so the already-computed Multicur report (+67.5% with the
piggy bank, no stop-out) is NOT affected by this gap. Any FUTURE basket
built from a leg .set with either field nonzero would silently ignore
that portfolio-level limit.

Fix sketch (not started): `run_portfolio()`'s merged event loop already
knows every leg's current order state each tick (needed for the shared
piggy bank / stop-out check) — `is_max_pair_block`/`is_currency_block`
would read from that same per-tick snapshot (count of legs with
`orders_count.all() > 0`, and of those, how many share the candidate
leg's base/profit currency via `symbol_spec.currency_base`/
`currency_profit`), gating each leg's own `_can_open_first_order()` call
that tick. Needs `PortfolioLeg` to carry `max_trade_pairs`/
`currency_block` (currently dropped at conversion since `EngineSettings`
has no field for them - `_UNSUPPORTED_NONZERO` swallows the value into a
warning string only). Not attempted this session — flagged per user
request (2026-07-19) as a real, scoped gap rather than fixed blind;
revisit when a real MultiCur-family .set actually sets either field
nonzero, or before task #105's basket work resumes.

### 8.5 swap_mode ignored — the POINTS swap formula is applied
### unconditionally, every non-FX (percent-mode CFD) run is UNVERIFIED
### (found 2026-08-08, task T37)

**ЗАКРЫТО 18.08.2026 ОТКАЗОМ (T-023), а не реализацией, и разница важна.**
`SymbolSpec.swap_settings()` теперь ветвится по `swap_mode` и БРОСАЕТ
`UnsupportedSwapMode` на любом режиме, кроме 1 (POINTS) - включая 0
(DISABLED) и отсутствие поля. Прогон по процентному CFD больше не выдаёт
правдоподобное бессмысленное число молча: он не начинается.

Процентная ветка НЕ реализована СОЗНАТЕЛЬНО. Написать её по документации и
объявить сделанной значило бы заменить один непроверенный расчёт другим;
по правилу этого файла она станет поддержанной только после сверки с
реальным проходом MT5 хотя бы по одному процентному символу, а такого
символа в проекте пока нет. До тех пор раздел остаётся UNVERIFIED - но
теперь недостоверность ГРОМКАЯ, а не тихая.

Сторожа два, и они с разных сторон: `tests/test_swap_mode_refusal.py`
(12 проверок, среди них отрицательный двойник - все спеки кэша обязаны
проходить) и `scripts/swap_mode_census.py` в preflight, который отвечает на
другой вопрос: что УЖЕ лежит в кэше.

`swap_mode` is read from the symbol specification (symbol_spec.py:69),
stored on the spec card and passed along, but consumed by NO calculation
anywhere: costs.py:108 unconditionally applies the POINTS formula
(`lot * points_per_day * point_size * contract_size * nights`). That is
correct for FX (mode 1 = SYMBOL_SWAP_MODE_POINTS), which is exactly why
the defect is invisible today — every symbol this project has ever run
happens to use points mode. CFDs on indices/oil/stocks normally use
PERCENT mode (an annual rate applied to the position volume); feeding a
percent rate into the points formula yields a plausible-looking but
meaningless number, not a crash — nothing fails loudly.

Same defect class as the stops_level=0 EURUSD assumption that hid real
broker "Invalid stops" rejections until GBPJPY (task #105 field audit;
CLAUDE.md's no-unverified-"broker never rejects this" principle): an
unexercised assumption looks bit-perfect on every config that never
touches it.

Status: any non-FX run is UNVERIFIED until the engine actually branches
on swap_mode and the percent path is verified against a real MT5 Tester
agent log for at least one percent-mode symbol. The core fix is a
separate escalation (core work, not lab; this entry is the documentation
mark only) — "MT5-compatible/static mode" (§7.1) must not be claimed for
instrument classes whose overnight cost model has never been represented.
Blocks the indices/oil/stocks expansion (BrokerR non-FX question,
2026-08-08). Backlog entry: docs/TLAP_BACKLOG.md T37; full task text:
docs/tasks/Т37-Т60_полные_тексты_2026-08-11.txt (Т37).

MEASURED, 2026-08-16 — "every symbol happens to use points mode" is no
longer a belief: a census of all 59 `spec.json` files in `tick_cache`
returns swap_mode = 1 for every one of them. So the defect is real and
dormant, in the precise sense that nothing in the project currently
exercises it.

AND THE MARK NOW HAS A CALLER, which a documentation mark alone did not.
`scripts/swap_mode_census.py` refuses any cached spec whose mode the
engine does not model, and `scripts/preflight.py` runs it on every
pre-commit ("режим свопа у символов кэша"). Modes 0 (DISABLED) and a
MISSING field are refused too, deliberately: "no swaps" and "swaps in
points" are different worlds, and an absent key must never read as mode 1.
Both directions are under test (`tests/test_swap_mode_census.py`, 7 cases,
each refusal with its own positive twin).

That guard is a stand-in, NOT the fix. The real place to refuse is
`SymbolSpec.swap_settings()` — the single funnel from a spec into the cost
model — and it lives in `python_bridge/**`, which is edited only when no
workers are alive (the `live_code_guard` hook). When that guard lands, keep
this one: it answers "what is already in the cache", not "what is being
computed right now".

### 8.6 Schedule mechanisms (pauses, intraday windows, daily close) —
### UNVERIFIED against a real MT5 pass, and one of them already stands
### under a recommended gold result (marked 2026-08-16, task T-048; the T-048 task is closed, so
### since 2026-10-04 the VERIFICATION against a real MT5 pass is owned by T-243 - blocked while the
### tester channel is dead - and the three port divergences read out of the sources later are the
### UNVERIFIED rows of the mechanism table: T-336 (daily close), T-339 (window family), T-349 (bite))

Five mechanisms were ported "for completeness" in the 2026-07-05 audit and
are empty by default exactly as in the EA:

| setting | gate |
|---|---|
| `trade_pauses` | `gating.is_trade_time` (gating.py:158) |
| `new_position_pauses` | `gating.is_first_order_time` (gating.py:166) |
| `intraday_first_order_windows` | `gating.is_first_order_time` (gating.py:167) |
| `intraday_stop_trade_windows` | `gating.is_stop_trade_time` (gating.py:176) |
| `close_all_orders_daily_time` | `gating` daily close (gating.py:192-194) |

**Status: UNVERIFIED — not "safe", not "microscopic".** Not one of them has
ever been compared against a real MT5 Tester pass with a NON-EMPTY window.
An empty window exercises nothing, so every parity number this project owns
was measured with all five switched off, and their agreement proves only
that off equals off.

**And the stake is higher than "a dormant mechanism", which is how this was
first written down.** The news pauses were switched ON on 2026-08-02 and
produced the largest measured improvement gold has ever shown — net_liq
+720 981 -> +1 447 197 (cards `XAU_NEWS_PAUSE`). So an unverified mechanism
is already carrying a recommended result, rather than waiting its turn empty.
Any number quoted from those cards must carry this caveat until a pass with
a non-empty window of each kind is compared to the tester.

Same class as §8.5 (`swap_mode`) and as the `stops_level=0` assumption that
hid real broker rejections until GBPJPY: an assumption no config touches
looks bit-perfect. CLAUDE.md's standing principle names this exact shape.

Practical moment to close it: T-031 (the session spread map) plans non-empty
`intraday_first_order_windows` directly, so the verification belongs there
rather than as a separate errand.

### 8.7 A ZERO-VOLUME order is accepted into the basket — the broker's
### `volume_min` refusal is NOT modeled, UNVERIFIED (found 2026-08-30,
### task T-180)

`max_lot` is a COEFFICIENT of the side's own base lot, not a lot. The engine
caps a knee at `max_lot * base` and rounds the product onto the volume grid
ONCE (`_lot_for_level`, tick_core.py:686-688 -> `_normalize_lot` :626-627,
`np.floor(lot * scale + 0.5) / scale` with `scale = 10 ** lot_exp` and
`lot_exp = 2`, engine/settings.py:89 - a default nothing in this project
overrides). A cap BELOW ONE therefore lands inside the rounding quantum:
`max_lot_base 0.28` with `lots_base 0.01` gives a ceiling of 0.0028 -> 0.00,
and fourteen knees of fifteen are added with ZERO volume. Doubling the base to
0.02 gives 0.0056 -> 0.01 and the side's volume jumps 16x from a 2x change:
what moved is the ladder's SHAPE, not its size.

**The EA is not the divergence here.** `calc_lot.mqh:212-217` applies the cap
before rounding and `logic_handler.mqh:338` rounds after - both already marked
verified in this file, and python matches them. **The BROKER is.** A real MT5
`OrderSend` of volume 0.00 is refused (`SYMBOL_VOLUME_MIN`); this engine
accepts it. `_add_level` (tick_core.py:1416-1439) takes the lot from
`_lot_for_level` straight to the margin gate with NO minimum-volume check, and
the pending-rung builder does the same (:2332). The phantom order then holds a
slot of `max_open_orders` AND advances the level counter the grid step is
computed from - it WIDENS THE GRID WITHOUT CARRYING RISK, and the card's floor
comes out understated. That floor is the denominator of income/floor, the
capital plank and the leg-release gate. Paired judging does not rescue it: the
bias sits in the base, identically in both arms of the comparison.

**Status: UNVERIFIED — not "harmless", not "microscopic".** No real MT5 Tester
agent log of such a config exists (none was ever dispatched to the tester), so
what the EA actually does after the refusal - retry the knee, skip it, abandon
the ladder - is unknown, and the engine models none of it. Same class as the
`stops_level=0` assumption that hid real "Invalid stops" rejections until
GBPJPY, and as §8.5 / §8.6: an assumption no config exercises looks
bit-perfect. The mark comes off ONLY after a comparison with a real agent log.

**MEASURED, so this is not a hypothetical (T-180 п.4).** Full sweep 03.09.2026
(`scripts/t180_degenerate_census.py`): of 164 205 cards, 18 185 (11.1%) carry a
cap below one on at least one side and 7 757 (4.7%) are degenerate -
`normalize(max_lot_base * lots_base) == 0.00` - across 67 catalogs of 353.
Re-counted 05.09.2026 over the catalogs champions are actually drawn from
(`scripts/t180_zero_lot_census.py`, `docs/reports/T180_zero_lot_census.txt`):
40 232 cards of the fifteen `V9_<SYM>_CONS` plus `V6_EURCAD_V2`, of which
4 407 (11.0%) are capped below one and 1 967 (4.9%) are degenerate. The
DISTRIBUTION is the finding: `V6_EURCAD_V2` is 42.0% degenerate and 10 of its
top-10 by income/floor are degenerate - culling them moves the top-10's mean
floor 1134 -> 1802 while its mean income FALLS 4829 -> 4524, so the ratio
4.261 -> 2.510 was bought from the DENOMINATOR, exactly as the mechanism
predicts. Among the fifteen V9 catalogs only `V9_GBPUSD_CONS` is heavily
affected (25.9% degenerate), and not one of the fifteen carries a degenerate
card in its top-10; 0 of the 15 effective champions (`scripts/champions.py`)
is degenerate today. Caveat on the numbers: floor here is the card's own
`equity_max_drawdown`, not the standard formula - the rows are comparable to
each other, not to a certified floor.

**WHAT ALREADY GUARDS, AND WHAT STILL DOES NOT.** The sampler no longer draws
such a config (`search_space.py:617-660` bounds `max_lot_base` by the
already-drawn `lots_base`), and the preflight now REFUSES one arriving from any
other source - `config.zero_lot_sides()` / `SupervisorConfig.validate()`
(config.py:531, 1863-1886), the gate every driver passes through
(`supervisor_worker.py:253` raises on it, the optimizers prune on it,
`pretester_gates` chains it first). Guarded by `tests/test_t180_zero_lot.py`,
which also pins the validator's rounding REPLICA against
`TickGridEngine._normalize_lot` itself, so a change to the engine's rule fails
a test here rather than silently splitting the two. That refusal is a gate in
FRONT of the engine; what the engine itself now does is the next paragraph.

**THE PYTHON SIDE IS NOW CLOSED AT BOTH RUBEZH (07.09.2026, T-180 п.2).** The
gate: `config.zero_lot_sides()` / `SupervisorConfig.validate()` (config.py:531,
1863-1886) refuses the config before a tick is read. The engine: a zero volume
is REFUSED at the three places an order is born and counted in
`TickGridEngine.zero_volume_orders_refused` (counter :479, helper
`_refuse_zero_volume` tick_core.py:1310-1349; call sites `_open_first_order`
:1451, `_add_level` :1486, `_build_gap_ladder` :2411) with its own
`gate_denials` keys `fo_zero_volume` / `add_zero_volume` /
`ladder_zero_volume`, surfaced in the run result as
`zero_volume_orders_refused` (supervisor_worker.py:819-820, 911). The condition
is `lot <= 0.0` and nothing wider: everything the engine sends has been through
`_normalize_lot`, so on the `lot_exp = 2` grid its smallest non-zero volume IS
0.01 = `volume_min` on every account this project has run, and refusing at
`market_lot_min` instead would be a broker behavior nobody has seen. Guarded by
`tests/test_t180_zero_volume_engine.py` - every scene PAIRED against a twin
differing by one number (cap 0.28 with base 0.01 refuses and the basket stays
one-kneed; base 0.02 revives it at 0.01 lot and the counter stays 0).

**THE MARK STAYS. This closes the phantom, not the parity question.** What the
real EA does with the order the broker refuses is still unknown, so the engine's
"refuse and count" is a CHOICE, not a modeled fallback - it matches the broker
(the order does not exist) and deliberately does not invent the EA's reaction to
it: `_add_level`'s no_gap fallback is the EA's answer to "не достаточно средств"
and was NOT reused here. Lifting the mark still needs the agent log named below.

**WHERE A REFUSAL WOULD HAVE TO LIVE, PATH BY PATH (re-checked 06.09.2026).**
The backtest engine holds exactly ONE volume floor, and it sits on a different
path: `market_lot_min` guards only the balance-scaled base lot (`_base_lot`,
tick_core.py:660-662, reached solely when `currency_for_min_lot > 0`). The cap
path has none - `_lot_for_level` returns the rounded product as-is
(tick_core.py:686-688), `_add_level` hands it to the margin gate and appends the
Order untouched (tick_core.py:1418-1435), and the pending-rung builder does the
same (tick_core.py:2332). `_margin_gate_allows` (tick_core.py:1596-1618) cannot
serve as an accidental filter either: a zero-volume order asks for zero margin,
and the gate is off unless a caller wires `_free_margin_fn` on. The fast engines
inherit that `_add_level` verbatim (`VectorizedTickGridEngine(TickGridEngine)`,
tick_core_fast.py:159), so slow and fast share the gap exactly. Knee 1 never
lands at zero - `lots` is clamped to `SUP_MIN_LOTS = 0.01` (settings.py:48, 498)
- which is precisely why a degenerate side still OPENS a basket it can then
neither extend nor close. The LIVE twin is the asymmetry worth recording:
`LiveTickGridEngine._add_level` (live/engine_live.py:174-195) goes through the
port and already owns a refusal branch (`_note_refusal("add_level", res)` ->
`_deny("add_broker")`), so a live run would take the broker's answer whatever it
is, while the backtest engine has nowhere to put one. That branch has never been
exercised with a zero volume: it is a PATH, not an observation.

**THE PRICE OF THE GAP IS NOW MEASURED, AND IT IS NOT A FLOOR CORRECTION
(05-06.09.2026, T-180 x T-169 п.3).** The п.1 gate found live victims the day it
landed: the T-169 `mts43200` arm refused to start on `T58_EURGBP` fold0, whose
champion carries `max_lot_base_sell 0.46 x lots_base_sell 0.01 = 0.0046 -> 0.00`
- that sell side had never traded, in any leg of that campaign. A census over
the fold champions of the eight walk-forward campaigns found **13 of 74 (18%)
degenerate**: T40A_GBPJPY 5 of 9, T58_EURGBP 2, T58_GBPCAD 2, T40B_GBPJPY 2,
T58_EURCHF 1, T58_NZDCAD 1, T40A_EURCAD 0 of 10, T40B_EURCAD 0 of 10. Those 13
folds were re-run 06.09 with the cap REMOVED (`max_lot_base = 0`, 104 legs,
`scripts/t169_mts_ladder.py --wf-rebase`): on the OOS legs the base arm's median
net-liquid went **201 -> 492 (x2.4) and its HANGS 13 -> 3**, with the median
trade count essentially unmoved (147 -> 135); the `mts14400` arm went 142 -> 391,
hangs 13 -> 3. Per campaign: T40A_GBPJPY 288 -> 514 (hangs 5 -> 0), T40B_GBPJPY
421 -> 849 (2 -> 0), GBPCAD 69 -> 214, NZDCAD 76 -> 181, EURCHF -480 -> -333,
EURGBP -198 -> -128. So the phantom side does not merely understate a floor:
**the hangs of those folds were its CONSEQUENCE** - a grid whose other side
cannot build a ladder never gets closed by it - and a lever (the 12 h throttle)
was judged on exactly those numbers. The figures are repeated here on purpose:
the rows they come from live in `run_catalog/<campaign>/runs.json`, which is
gitignored; docs/FINDINGS.md's 06.09 entry carries the same ones.

**CONDITION FOR LIFTING THE MARK, SHARPENED.** A real MT5 Tester agent log of a
config whose effective ceiling `max_lot_base * lots_base` rounds to 0.00 - i.e.
a product below 0.005 at `lot_exp = 2`, the case where the knee is actually
dispatched at volume 0.00 - showing what the EA does with the order the broker
refuses (retry it every tick, skip that knee and continue, or stop building the
ladder), plus an engine that models that exact fallback. Nothing weaker: an
argument about what the tester "would" do is not evidence for this row, and the
numbers above are evidence about the SIZE of the gap, not about its shape. One
obstacle belongs in the same breath, because it is self-inflicted: since 05.09
no ordinary driver can dispatch such a config any more - the п.1 gate
(`SupervisorConfig.validate()`) refuses it - so the verification pass has to be
built deliberately around that gate instead of being sampled from a catalog.
### 8.8 Derived per-tick arrays: 67 bytes a tick, and where they went
### (T-222, 07.09.2026) - a MEMORY note, not a parity gap

Not a divergence from the EA: every number below is bit-identical to what the
engine produced before. It sits here because the parity path is where the
arrays live, and because the next person to add a full-length array should see
the price tag first.

A worker's tape is an mmap that every process on the box shares. What made a
four-year FX worker cost 6-8 GB of PRIVATE memory (T-212 п.3, 05.09) was not
the tape but six arrays DERIVED from it, one element per tick each, private in
every slot: `schedule_idx_per_tick` per side (16 bytes a tick), the conversion
tape's `conv_times` (19.3, built twice), `spread_points` (8), `bar_range_pips`
(8), `minutes` and `days` (8 each) - 67 bytes a tick in total.

Three of those classes are gone. `conv_times` and the leg's own time keys are
now `.view("i8")` of the datetime64[ns] tape instead of an
`.astype("datetime64[ns]").astype("int64")` chain that built two private copies
of numbers the mmap already held (engine/derived_prep.py::times_ns_i8; a
datetime64[ns] array IS its own nanosecond count). `days` is not stored at all:
`floor(floor(x/60e9)/1440) == floor(x/86400e9)` for every x, so the day key is
the minute key, and a searchsorted over a monotone key is the searchsorted over
its monotone preimage (`MinuteKeys`). `minutes` is the same story, and the
sidecar a caller may still supply through `_precomputed_derived["minutes_i64"]`
is read where it always should have been - `run_interleaved_fast` used to build
its own private array on exactly the branch supervisor_worker takes.
`bar_range_pips` cannot be answered from a view (it is a per-bar cummax/cummin),
so it is computed ONCE into an .npy beside the tick sidecars and served with
`np.load(mmap_mode="r")` - the trick engine/spread_prep.py already played for
padded prices. Bit-identity there is construction, not argument: the same
`fills.compute_running_bar_range_pips` writes into a memmap through `out=`.

MEASURED, one worker, EURUSD 2025-01-01..2025-06-22, 14 984 349 ticks, Windows
private bytes sampled 4x a second by scripts/mem_probe.py:

| driver | peak before | peak after | engine plateau before | after |
| --- | --- | --- | --- | --- |
| interleaved (`--interleaved`) | 1396.6 MB / 97.7 B per tick | 1265.5 / 88.6 | 1283.6 MB / 85.7 | 938.6 / 62.6 |
| single-side (the gate's own path) | 948.5 MB / 66.4 B per tick | 916.3 / 64.1 | 824.7 MB / 55.0 | 704.2 / 47.0 |

The plateau fell by 23.0 bytes a tick on the interleaved path - the full 3 x 8 -
and by 8.0 on the single-side path, where `minutes`/`days` were never built and
only the bar-range sidecar applies. scripts/verify_engine_determinism.py returns
all eight anchor numbers unchanged (net_profit 677.83, max_dd 505.31, rf 1.3414,
ulcer 1.128, martin 600.8892, payoff 3.704, trades 183, stopped_out False, tick
count 14 984 349).

WHAT REMAINS, with numbers, because the peak did not fall as far as the plateau:
the import floor is 531.6 MB before a single tick is read (python + numpy +
pandas + pyarrow + MetaTrader5) and does not scale with the tape; `spread_points`
is still 8 bytes a tick and private (T-223 owns that line); and the PEAK now
lives in the post-engine report pass - detect_stop_out_streaming plus
equity_metrics_streaming plus the hourly curves - which on this window costs
~330 MB above the engine plateau and is the next honest cut, not the tape.
`schedule_idx_per_tick` (16 bytes a tick) is untouched and still private on every
run with a settings schedule.

### Doubling `lots_base` is NOT a scaling of the curve, and at the doubled lot
### the free-margin gate is UNVERIFIED (found 2026-09-16, task T-328)

T-286 measured a basket at lot 0.02 against the same basket at 0.01 by
MULTIPLYING the hourly curves by two. Two separate gaps make that arithmetic,
not a run.

**The ladder is not proportional per knee.** The knee lot is normalized onto
the 0.01 grid ONCE, at the end (`_lot_for_level`, tick_core.py:704-707 ->
`_normalize_lot` :633-646). At base 0.01 the quantum EQUALS the base, so the
ladder is quantized to whole multiples of it; at 0.02 it is quantized to half
multiples. On the engine's own defaults (multi_lots_factor 1.4, max_lot 8.0,
mult_stop 10, max_open_orders 15) four knees of fifteen disagree with exact
doubling: cumulative volume runs 2.33x at depth 3, 2.20x at 4, 2.06x at 7 and
settles at exactly 2.00x from depth 8. At least one disproportionate knee
appears in 74.2% of the sampler's factor/cap band. The lot-weighted average -
the basket take-profit base (`take_profit.py:44-49`) - shifts by up to 0.14 of
a grid step, so the basket closes at a DIFFERENT price on a different tick.
This is the same rounding mechanism the T-180 section names for caps below
one, but it does NOT need a cap below one: the default configuration shows it.
Direction of the error for any study that multiplies a curve: the shallow
basket at the doubled lot is HEAVIER than 2x, so a floor computed by
multiplication is UNDERSTATED, and a stop-out found that way arrives LATER
than it would in life.

**The money gate is off in the single path.** `_free_margin_fn` is None by
default and `_margin_gate_allows` then returns True with no check
(tick_core.py:417-422, :1690-1691); `enable_free_margin_check` defaults False
(loadtest/supervisor_worker.py:155). The portfolio path always installs the
gate (engine/portfolio.py:621-624) and so does the live path
(live/account.py:105-108). So in a single-leg study the ladder can never be
cut for want of money, while a real MT5 at the SAME deposit and twice the lot
would start refusing with "not enough money" somewhere down the ladder.

**Status: UNVERIFIED.** No real MT5 Tester log of a doubled-lot pass at an
unchanged deposit exists. The line at :185 covers the gate only in its ENABLED
form; the case "same deposit, doubled lot" is owned by nobody until T-328.

## Adaptive mode: the schedule stamp (T-582, 11.10.2026)

**The schedule sees the hour it stands in.** `build_schedule_rows` (python_bridge/precompute_backtest_overrides.py) stamps each row with the OPEN time of its bar but computes it from the bar's
full high / low / close; `SettingsSchedule.index_for_time` applies the latest row whose stamp is <= now, so inside an hour the settings already know that hour's range. Black box through the public
API (11.10): one second after bar k opens, grid_step 25 -> 54 and take_proffit 18 -> 39 when ONLY bar k's range changes by 100 pips; one second BEFORE it nothing changes. bridge_replay.mqh documents
the row time as the CLOSE of the bar. Measured on seven pairs over four years: docs/reports/T581_schedule_shift.txt (FINDINGS T-582.1: money moves by more than 10% on 6 pairs of 7) and
docs/reports/T581_arm_kpi.txt (FINDINGS T-582.2: the certified ratio of the static set is below the card's on 7 of 7).

**Status: UNVERIFIED.** Which stamp semantic the MT5 tester applies (the open or the close of the bar) has no real Tester log to compare against, and the adaptive-mode numbers above were verified only in
static mode. Owned by T-582 (items 4 and 5): the stamp fix in python_bridge only in a window by the operator's word, with an explicit version field of the stamp.

## UNVERIFIED ROWS ADDED 03.11.2026 (T-645 index CFDs, T-646 fills across a mid-session gap)

Appended at the END on purpose: rows inserted mid-file shift every path:line citation below them. Rows 1-5 belong with section 5 (execution and closing), rows 6-7 with section 6 (costs).

| EA feature | Where in MQL | Python | Status | Note |
|---|---|---|---|---|
| **WARNING UNVERIFIED (T-646): A TAKE / A PENDING ACROSS A MID-SESSION DATA HOLE FOLLOWED BY A JUMP OF HUNDREDS OF PIPS - FILLED AT THE FIRST TICK PAST THE LEVEL, THE BASKET KEEPS THE WHOLE OVERSHOOT** | the server-side TP of every position (set_tp) and the tester's fill of a stop order; how a real MT5 tester / broker fills either after a HOLE in the quote stream inside a trading session is not established by any log or source here | take: the whole basket at the crossing tick's bid/ask (tick_core.py:4167-4181, pending-mode branch :3762-3767, fast walk tick_core_fast.py:1142-1154); a pending rung at the worse of rung and tick (tick_core.py:3390-3391); the knee-add and op_stop-ladder lines are in docs/tasks.yaml T-646.core_1103 | **WARNING UNVERIFIED - OWNER T-646** | UNVERIFIED (T-646, 03.11.2026; core-digger answer recorded in docs/tasks.yaml T-646.core_1103). VERIFIED: the take past the level on WEEKEND gaps (the 'Server-side TP' row above, ENGINE_PARITY.md:182, commit 95e7721: real passes kept a +112-pip Monday overshoot) and pending slippage on SMALL moves only (CORE_LOG #108 UPDATE 3). NOT VERIFIED: a hole INSIDE a session followed by a jump of hundreds of pips - the SNB day 2015-01-15 (NZDCHF: a 904-second hole in the Dukascopy tape, four sell cycles give 1237 of the day's 3602, a 10-knee basket 952 against a median of 93, docs/reports/T641_reader_recount.txt point 5) and the flash crash 2019-01-03 (AUDCAD). Whether MT5 fills there at the level, at the first price beyond it, or with a broker-side slippage limit is a broker assumption with no tester log behind it; the engine's answer (the basket keeps the whole overshoot) is the most generous one. Floors on the T-641 window are not moved; income on gap days is. The code vintage that moved exactly these fills since 01.10 is most likely e3ee6f2b (T-523 R1) - inferred, not measured. Related rows: ENGINE_PARITY.md:186 (T-501), :174 (T-425). Owner of the verification and of the income census: T-646 (a real tester log needs T-243). |
| **WARNING UNVERIFIED (T-645): THE MARGIN OF AN INDEX CFD IS COMPUTED BY THE FOREX FORMULA AT ACCOUNT LEVERAGE - THE SYMBOL'S CALC MODE AND MARGIN RATE ARE NOT SymbolSpec FIELDS** | the tester's margin of a position follows SYMBOL_TRADE_CALC_MODE: Forex is lots x contract x price / leverage, the CFD modes bring in the symbol's margin rate and plain CFD does not divide by the account leverage at all (ENUM_SYMBOL_CALC_MODE, MQL5 reference; not checked against a log here); the EA's free-margin check reads that margin | lot x contract_size x price / account_leverage on every path: tick_core.py:665 (`_current_margin_usd`), engine/hedged_margin.py:65-67 (the hedged formula), margin_check.py:93 (depth sizing); python_bridge/symbol_spec.py has no calc-mode and no margin-rate field | **WARNING UNVERIFIED - OWNER T-645** | UNVERIFIED (T-645, 03.11.2026; found by core-digger for T-638, report quoted in T-638.core_1103; no index has ever run in the engine). Right for FX (calc mode Forex) and therefore invisible on every symbol run so far. On an index CFD the formula gives a plausible number that is not the broker's: wrong free margin, wrong gate refusals, wrong stop-out level, and nothing fails loudly once a spec.json is pasted in. The broker's values (order_calc_margin, calc mode, margin rate of .US500Cash .USTECHCash .US30Cash .DE40Cash .JP225Cash) come only from the Robo terminal by the operator's word (T-645 accept 2); CFD margin by calc mode is T-645 accept 3. Must stand here BEFORE any index engine run (T-645 accept 1). |
| **WARNING UNVERIFIED (T-645): margin_hedged IS TURNED INTO A RATIO PER CONTRACT SIZE - ON AN INDEX CFD A margin_hedged OF 0.5 BECOMES 0.5 / contract (JP225: 0.005 OF A FULL LOT)** | SYMBOL_MARGIN_HEDGED has two documented readings (MQL5 reference): an absolute money value per hedged lot when SYMBOL_MARGIN_INITIAL is set, else a contract size fed through the calc-mode formula; which one the broker uses is the broker's choice | `_mh_ratio = margin_hedged / contract_size` (supervisor_worker.py:742-743), then `margin_hedged = _contract x _mh_ratio` per side (:752), consumed by engine/hedged_margin.py:66 | **WARNING UNVERIFIED - OWNER T-645** | UNVERIFIED (T-645, 03.11.2026). For FX the ratio is 50000 / 100000 = 0.5 and matches the probes (the free_check row above). For an index the code assumes the contract-size reading without asking: with the 0.5 quoted in T-645.why the hedged overlap of JP225 costs 0.005 of a full lot, i.e. close to free; if Robo means money per lot (or sets SYMBOL_MARGIN_INITIAL), the number is wrong by orders of magnitude in an unknown direction. Silent: no refusal, no warning. Needs symbol_info (margin_initial, margin_hedged, calc mode) from the Robo terminal (T-645 accept 2). Owner: T-645. |
| **WARNING UNVERIFIED (T-645): NO HOLIDAY OR EARLY-CLOSE SESSIONS, AND 'NO QUOTE TICKS WHILE CLOSED' IS ASSUMED - FALSE ON A FOREIGN (DUKASCOPY) TAPE** | broker-side `[Market closed]` refusals off the symbol's real session table, holidays and shortened days of the index's home exchange included | `symbol_spec.trade_closed_windows()`: minute-of-day windows from the probed sessions, with NO weekday and NO date axis; its docstring (symbol_spec.py:300-316) relies on 'no quote ticks exist then' for the Friday / weekend edges | **WARNING UNVERIFIED - OWNER T-645** | UNVERIFIED (T-645, 03.11.2026). Holds on the broker's own tape: the broker sends no quotes while closed, so a tick-driven engine cannot act. A Dukascopy tape is not the broker's - it may quote through hours and days on which Robo's index CFD does not trade (exchange holidays, early closes, the daily break), and on those ticks the engine would open, add and take where the real tester refuses with [Market closed]. A symbol whose weekdays differ already refuses loudly (symbol_spec.py:312-316); a holiday or an early close on ONE date is not covered by that refusal. Index sessions need a tester probe and the tester is gone (T-243); the session table comes from the Robo terminal (T-645 accept 2). Owner: T-645. |
| **SETUP TRAP, WARNING UNVERIFIED (T-645): A FOREIGN INDEX TAPE ON A 0.001 PRICE GRID AGAINST THE BROKER'S 0.1 TICK - THE SPEC POINT MUST BE THE BROKER'S, NOT THE TAPE'S** | the broker's price grid (SYMBOL_POINT / tick size); the EA's layer::correct_price rounds to the symbol's digits | the engine takes spec.point verbatim for every symbol but EURUSD (supervisor_worker.py:604) and derives the rounding digits from it (tick_core.py:553); scripts/fetch_dukascopy_ticks.py:168-171 writes the tape as integers x the TAPE's point | **WARNING UNVERIFIED - OWNER T-645** | UNVERIFIED (T-645, 03.11.2026) - a trap of the setup, not a defect of a code line. Dukascopy quotes these indices on a 0.001 grid, Robo on a 0.1 tick. A spec.json that carries the tape's point (1e-3) puts every pip-denominated input (step, take, distances) 10x off (T-645.why: 'spec point must be Robo's 0.1 not the tape's 1e-3'); a spec with Robo's 0.1 rounds the engine's own levels to 1 digit while the tape's bid/ask keep 3, so level crossings are tested between two grids and a tape price the broker could never quote can fill. Before any index run: the spec point is the broker's, and the tape is either re-quantized to the broker's tick or the difference is named in the run. Owner: T-645. |
| **WARNING UNVERIFIED (T-645): THE TRIPLE SWAP IS HARDCODED TO THURSDAY 00:00, swap_rollover3days IS STORED BUT NOT READ** | the tester charges the triple swap on the night named by SYMBOL_SWAP_ROLLOVER3DAYS | engine/costs.py:89-94 (`day == 3` -> 3.0, Saturday / Sunday skipped), the rollover hour a constant ROLLOVER_HOUR = 0 (costs.py:50); SymbolSpec.swap_rollover3days (symbol_spec.py:122, filled at :253) is consumed by no calculation | **WARNING UNVERIFIED - OWNER T-645** | UNVERIFIED (T-645, 03.11.2026). Right for every symbol run so far (FX, triple on the Wednesday night, solved from 6 real cycles - the Swap row above). A symbol whose spec names another day is charged the triple on the wrong night, silently - same class as section 8.5, but 8.5 now refuses loudly and this does not. Index swaps are swap mode 5 and refused today (section 8.5), so this gap opens the day 8.5 is fixed. Owner: T-645 (the triple day from the spec, accept 3). |
| **WARNING UNVERIFIED (T-645): THE FX COMMISSION DEFAULT 0.001% OF NOTIONAL IS APPLIED TO ANY SYMBOL WHOSE spec.json HAS NO COMMISSION FIELD** | the broker's commission schedule per symbol and account type (not part of symbol_info) | `SymbolSpec.commission_percent_of_notional = 0.001` by default (symbol_spec.py:131), so a spec without the field inherits the BrokerR-ECN FX number | **WARNING UNVERIFIED - OWNER T-645** | UNVERIFIED (T-645, 03.11.2026). The 0.001% is proven for Robo ECN FX only (the Commission row above, 08.07 via no-loss TPs). On an index CFD the real charge may be zero, a per-lot fee or another percent; the default silently charges the FX number on the index notional (contract x price). Robo's commission for the five index symbols comes from the terminal or the account terms (T-645 accept 2); per-symbol commission is T-645 accept 3. Owner: T-645. |
