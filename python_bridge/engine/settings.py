"""EngineSettings mirrors logic/setting.mqh's setting_t field-for-field, with
defaults taken from the EA's actual shipped inputs (logic/defines.mqh) - not
invented values. The supervisor only ever overrides 5 fields (grid_step,
take_proffit, mult_stop, multi_lots_factor, max_lot - confirmed by reading
logic/bridge/bridge_apply.mqh), so every other tier threshold here must stay
at its real EA default or the engine silently diverges from what actually
runs, live or in the Tester.

Values are pips/coefficients as the EA inputs express them (not yet
multiplied by bit_multiplier/point size - that conversion happens where the
engine actually needs price units, same separation of concerns as the MQL
side keeps between settings.mqh and layer_market.to_points()).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from .riskoff import normalize_windows

# Mirrors bridge_apply.mqh's SUP_MIN/MAX_* - the only place a supervisor
# override is allowed to move these 5 fields. Kept in one place so the
# Python engine and the live EA bridge can't silently disagree on range.
SUP_MIN_GRID_STEP_PIPS = 5
SUP_MAX_GRID_STEP_PIPS = 2000
SUP_MIN_TAKE_PROFFIT_PIPS = 1
SUP_MAX_TAKE_PROFFIT_PIPS = 5000
SUP_MIN_MULT_STOP = 0
SUP_MAX_MULT_STOP = 20
SUP_MIN_MULTI_LOTS_FACTOR = 1.0
SUP_MAX_MULTI_LOTS_FACTOR = 3.0
SUP_MIN_MAX_LOT_COEF = 0.0
SUP_MAX_MAX_LOT_COEF = 50.0

# NOT from bridge_apply.mqh - `lots` (S_/B_MinLot) is set at construction
# time only, never part of the EA's 5-field live-override mechanism, so
# there is no real SUP_MIN/MAX_LOTS to mirror. This is this PROJECT's own
# safety ceiling (2026-07-15, STATE.md's "DEFAULT_ACTIVE_FIELDS margin-
# prunes ~100%" finding): AUTHOR_RANGES["MinLot"] used to sample up to 30 -
# 3000x the EA-shipped 0.01 default - with nothing downstream ever
# rejecting an absurd value before it reached margin_check.check_both_
# sides() (which correctly rejected nearly every one, hence the near-total
# pruning). Tightened together with a matching AUTHOR_RANGES cut
# (config.py) as the two-layer fix: AUTHOR_RANGES narrows what Optuna ever
# SAMPLES, this clamp is the hard ceiling every construction path gets
# regardless of where the value came from (a --tune override, a future
# AUTHOR_RANGES widening, a hand-built SupervisorConfig).
SUP_MIN_LOTS = 0.01
SUP_MAX_LOTS = 1.0


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


@dataclass
class EngineSettings:
    # --- Supervisor master switches (bridge_command.mqh/bridge_apply.mqh's
    # open_positions/open_first_order - the ONLY fields a live/replay
    # override can set besides the 5 tiered ones below). open_positions
    # gates BOTH first-order opens AND level-adds (ANDed at the top of
    # is_can_open_order() in logic_handler.mqh); open_first_order alone
    # gates only brand-new cycles, letting an in-progress grid keep adding
    # levels. See engine/schedule.py for how a time-varying supervisor
    # decision sequence drives these (and the 5 tiered fields) dynamically -
    # these two defaults (always True) are what a STATIC EngineSettings
    # with no schedule attached behaves as, unchanged from before.
    open_positions: bool = True
    open_first_order: bool = True

    # --- Position sizing (base lot, not supervisor-tunable) ---
    lots: float = 0.01                    # S_MinLot / B_MinLot
    # Balance-scaled base lot (0 = fixed lots). v1.43 input name:
    # S_/B_CurrencyForMinLot; renamed CurrencyFor001Lot in later bot
    # versions (v1.54 release notes, 2026-07-09) - same meaning: account
    # currency per `lots` of base lot, recomputed at every cycle's knee 1.
    # Needs the interleaved account context (cross-side balance) - a
    # sequential run raises loudly when this is nonzero.
    currency_for_min_lot: int = 0
    # v1.54 MM block around CurrencyFor001Lot (defaults = exact v1.43
    # behavior): funds = (balance, or EQUITY when use_balance_for_mm is
    # False) - not_used_currency (a broker bonus that does not back the
    # account), x used_currency_percent/100; then the v1.43 formula
    # lot = truncate(lots * funds / currency_for_min_lot, lot_exp).
    not_used_currency: float = 0.0        # NotUsedCurrency (ex-NotUsedBalance)
    use_balance_for_mm: bool = True       # UseBalanceForMM: False = equity-based
    used_currency_percent: float = 100.0  # UsedCurrencyPercent
    market_lot_min: float = 0.01          # broker SYMBOL_VOLUME_MIN floor (calc_lot_by_balance)
    lot_exp: int = 2                      # decimal places for lot rounding, matches typical lot_step=0.01

    # --- Grid step tiers (calc_grid_step.mqh) ---
    grid_step: int = 16                   # supervisor-tunable (pips)
    grid_level: int = 6
    grid_value: int = 1
    grid_level2: int = 10
    grid_level2_add_pips: int = 6
    grid_level3: int = 0                  # 0 = disabled
    grid_level3_add_pips: int = 0
    grid_stop: int = 0                    # 0 = uncapped

    # --- Take-profit tiers (calc_take_profit.mqh) ---
    # tp_level_without_loss is the EA's actual shipped default (defines.mqh:
    # S_TakeProffitType/B_TakeProffitType = tp_level_without_loss) - this
    # project used "tp_avg" as the Python default from early on instead,
    # over a since-resolved concern about take_profit.py's
    # level_without_loss_price() (see that module's docstring: a suspected
    # 10x pip/point scaling bug in the native to_points() call it ports -
    # confirmed 2026-07-06, by reading layer_market.mqh directly, to be a
    # non-issue: to_points(pips) just multiplies by the point's own raw
    # price size, it does NOT apply bit_multiplier/any pip<->point unit
    # conversion despite the misleading name, and the Python port's direct
    # profit-per-lot -> price-shift derivation is algebraically identical
    # to the native formula once that's accounted for). Every prior
    # Python-engine-vs-real-MT5 comparison this project has run therefore
    # used a DIFFERENT take-profit algorithm than what real MT5 actually
    # runs by default - a genuine, previously-unknown contributor to this
    # project's whole margin_check/stop_out convergence-chasing effort.
    tp_type: str = "tp_level_without_loss"  # or "tp_avg"
    take_proffit: int = 14                # supervisor-tunable (pips)
    take_proffit_level1: int = 6
    take_proffit_level1_corr: int = 1
    take_proffit_level2: int = 0          # 0 = disabled
    take_proffit_level2_corr: int = 0
    take_proffit_level3: int = 0          # 0 = disabled (auto-switches to tp_level_without_loss)
    take_proffit_level3_fix_pips: int = 0
    take_profit_control_timing: int = 90  # seconds; 0 = disabled
    take_profit_control_noloss_fixpips: int = 3

    # --- Lot multiplier tiers (calc_lot.mqh) ---
    mult_type: str = "last_order"         # calc_lot_type_last_order (EA default) or "min_order"
    multi_lots_level1: int = 3            # S_MultStart / B_MultStart
    multi_lots_factor: float = 1.4        # S_Mult / B_Mult, supervisor-tunable
    multi_lots_level2: int = 11
    multi_lots_level2_corr: float = 0.02
    multi_lots_level3: int = 0            # 0 = disabled
    multi_lots_level3_corr: float = 0.0
    mult4: int = 0                        # 0 = disabled
    mult4_add: float = 0.0
    mult_stop: int = 10                   # supervisor-tunable; 0 = uncapped natively, but the
                                           # supervisor always sends a real number (see config.py)
    max_lot: float = 8.0                  # supervisor-tunable, coefficient x base lot

    # --- Gap control (calc_gap.mqh) ---
    gap_control: str = "op_stop"          # EA-wide default; "no_gap" | "inc_lot" | "op_stop"
    gap_max_order_stop: int = 3           # GapMaxStopOrders - 0 = no cap; native ships 3
                                           # (was wrongly 0 here until the 2026-07-07 parity
                                           # audit - confirmed 3 in both defines.mqh and a
                                           # real pass's input dump)
    gap_min_pips_from_market: int = 4
    gap_min_pips: int = 10
    # --- FarPendingOrdersDelete (v1.52+, TLAP T12 2026-07-17) ---
    # PROSE-DERIVED port: the reference MQL tree here predates v1.46 and
    # carries NO source for this feature; semantics come from the vendor's
    # own v1.54 parameter table (knowledge/setka_v154_param_table.txt:
    # 336-361) and are NOT MT5-A/B-verifiable with the current
    # release5.ex5 (built from the same pre-1.46 tree). A "far" pending =
    # the doc's own definition: a not-yet-activated pending carrying an
    # INDIVIDUAL stop - exactly tick_core's beyond_tp_line rungs (the
    # v1.43 fuse-bracket rows).
    #   "delete_none"                     - v1.43 behavior, rungs beyond the
    #                                       TP line get fuse brackets (default;
    #                                       all pre-existing sets unchanged)
    #   "delete_all_always"               - beyond-TP rungs are DELETED at
    #                                       each TP recalc instead of bracketed
    #   "delete_far_on_max_open_orders"   - at a fully-wound grid, delete ONE
    #                                       beyond-TP rung nearest knee 1
    #   "delete_near_on_max_open_orders"  - same trigger, delete the ONE
    #                                       nearest the TP line
    far_pending_orders_delete: str = "delete_none"
    gap_min_percent: int = 0
    gap_lot_koef: float = 0.5
    gap_last_order_koef: float = 2.0

    # --- First-order candle filter (logic_handler.mqh::can_open_first_order) ---
    # Sub-field defaults mirror the CONFIRMED native defines.mqh shipped
    # values (read 2026-07-07 from defines.mqh AND a real Tester pass's own
    # input dump): OpenFirstOrderTF=M1, OpenClose=true, MinPips=4, MaxPips=20,
    # ReversSignal=true. The MASTER switch is 0 (disabled) ON PURPOSE - not
    # the native 3 - per the user's 2026-07-07 decision: the filter now
    # exists in the engine (wired into tick_core.py via first_order_bars)
    # for late-stage/production-fidelity testing, but every ordinary lab run
    # AND the matching MT5 verification passes (which now send
    # CandlesToOpen1Order=0 - see optimize_supervisor_config.py) run
    # filterless. This exact asymmetry - filter silently ON in real passes,
    # absent here - flipped the SIGN of config f0dca765's 8-month profit and
    # was the root cause behind the whole Python-vs-MT5 divergence
    # investigation (PROGRESS.txt 2026-07-07).
    candles_for_open_first_order: int = 0     # 0 = filter disabled (native shipped default is 3!)
    candles_for_open_first_order_open_close: bool = True
    candles_for_open_first_order_min_pips: int = 4
    candles_for_open_first_order_max_pips: int = 20
    revers_signal_to_open_first_order: bool = True

    max_spread: int = 50                  # overridden in every backtest pass we run (see optimize_supervisor_config.py)
    max_spread_stop_trading_timing: int = 30  # MaxSpreadStopTradingTimining - cooldown once max_spread trips
    # touch_epsilon (core #108 UPDATE 41, made per-set 2026-07-25): treat an
    # EXACT decimal touch on the ADD gate as a fill (compare step - point/2).
    # PER-CONFIG, default OFF - never a global default: the fleet A/B showed
    # it is a coin-flip re-roll on op_stop grid-fate jobs (9 better/12 worse/9
    # same), decisive only where a set's year hinges on one exact touch MT5
    # filled (GBPCAD_s0/s1). Scoped here so it CANNOT leak across a sweep the
    # way the NEVOD_TOUCH_EPS env flag did (UPDATE 43). See TickGridEngine.
    # _add_step for the probe evidence and the per-set enable criterion.
    touch_epsilon: bool = False

    # conv_mark_hourly (core #108 UPDATE 49, 2026-07-26): upgrade the account-
    # guard / stop-out conversion mark from CALENDAR-DAY to HOURLY granularity.
    # UPDATE 36/37 mark the floating's PRICE part at the day's contemporaneous
    # rate; the documented residual was INTRADAY rate drift below the day
    # factor's granularity - measured live on CHFJPY_s5: python's marked peak
    # drawdown sits >$5 above 2450 across the whole 2445..2455 threshold
    # ladder while MT5's own (live-rate) peak stays under 2450, i.e. the
    # engines disagree by ~the intraday USDJPY move on the peak day. Hourly
    # keying shrinks that residual ~an order of magnitude while keeping the
    # fast walker's affine form exact within each hour (same epoch machinery,
    # 24x finer). PER-CONFIG, default OFF: determinism baseline untouched;
    # slow==fast keyed on the SAME hour boundary. Requires a conversion feed
    # (no-op for USD-quote symbols).
    conv_mark_hourly: bool = False

    # guard_conv_frozen (core #108 UPDATE 50, 2026-07-26 - THE CHFJPY_s5 root
    # cause): the EA's guard money measure converts through layer_market::
    # tick_value(), which is TOOL_CACHED - computed ONCE at the run's start
    # and FROZEN for the whole pass (framework/layer/layer_market.mqh:30).
    # A July-1 USDJPY of ~160.8 therefore prices a December drawdown ~7%
    # under its true value: the live-marked 2554 peak reads ~2374 to the EA
    # - under the 2450 threshold, NO fire - while python's contemporaneous
    # (U36 day / U49 hour) mark correctly reads it OVER and fires, losing 7
    # months. Under this flag the guard evaluators freeze the conversion
    # factor at the RUN'S FIRST TICK rate, replicating the EA bit for bit.
    # PER-CONFIG, default OFF (baselines/determinism untouched). The
    # STOP-OUT equity mark is NOT affected - that is the TERMINAL'S own
    # live accounting, a genuinely contemporaneous layer (U37 stays).
    guard_conv_frozen: bool = False

    # round_costs_to_cents (core #108 task #39, 2026-07-26): book commission
    # per DEAL and swap per position rounded to CENTS, the way the MT5 tester
    # and any real broker ledger actually books money (probe-verified with
    # cost_probe.mq5 on CHFJPY/CADJPY: per-deal comm -0.01 booked for a model
    # -0.0071 etc.). Unrounded, a small-lot CADJPY year-chain UNDER-charges
    # commission ~24% ($18/yr); large-lot chains slightly over. PER-CONFIG,
    # DEFAULT ON since 2026-08-18 by operator decision, together with
    # mt5_price_rounding - the two only work as a pair, and a fix that ships
    # switched off is a fix nothing calls. The determinism anchor was RE-TAKEN
    # for it rather than protected from it; the old flag-OFF numbers and the
    # measured move live in scripts/verify_engine_determinism.py.
    # See costs.order_cost_usd.
    round_costs_to_cents: bool = True

    # mt5_price_rounding (T-091, 2026-08-17): нормировать цены так, как это
    # ДЕЛАЕТ терминал, а не питоновским round(). Измерено пробником в самом
    # тестере: MQL округляет ДЕСЯТИЧНОЕ представление в 15 значащих цифр
    # половиной ОТ НУЛЯ, питон - двоичное число банковски, к чётному. На
    # золоте это ровно один пункт тейка на КАЖДОЙ одноордерной корзине (2887
    # замеренных), потому что уровень безубытка садится точно на половину
    # пункта. Порт и его сверка с терминалом - engine/mql_math.py.
    #
    # ПЕР-КОНФИГ, ПО УМОЛЧАНИЮ ВКЛЮЧЁН с 18.08.2026 - решением оператора,
    # потому что это ПОЧИНКА, а не опция: правило касается КАЖДОЙ цены движка.
    # Эталон детерминизма не защищали от него, а ПЕРЕСДАЛИ тем же решением.
    # Замер на воротах (EURUSD 2025-01-01..2025-06-01, оба флага): прибыль
    # 677.23 -> 677.83, то есть +0.09%; число корзин те же 183, просадка
    # 505.31 не изменилась вовсе. Значит на FX это сдвиг ДЕНЕГ, а не другая
    # траектория - и знак сдвига тот, что предсказывает механизм: питоновский
    # уровень безубытка стоял НИЖЕ тестерского, теперь совпадает.
    # Работает В ПАРЕ с round_costs_to_cents: без центовой комиссии уровень
    # до середины не доходит вовсе, и правило округления ничего не меняет.
    mt5_price_rounding: bool = True

    # force_max_spread (2026-07-25, user "всегда max spread"): a PYTHON-ONLY
    # worst-case execution stress. Per tick, clamp the spread UP to the
    # MaxSpread ceiling but never DOWN: effective_spread = max(real, max_spread).
    #   real <= max_spread -> raise to EXACTLY max_spread (bid/ask widened
    #     around a fixed mid) - you never catch the lucky tight spread, every
    #     tradeable fill pays the worst tolerated spread;
    #   real  > max_spread -> LEFT UNCHANGED - the max_spread gate still fires
    #     on those ticks and blocks trading exactly as before (that is why they
    #     need no widening: no fill happens there).
    # Because the raised ticks sit AT the threshold (== max_spread, not >), the
    # spread gate is unaffected on them, so the whole feature leaves the gate's
    # behavior identical and needs no A/B fork. PER-CONFIG, default OFF
    # (determinism/gate unchanged when off). No MT5-tester counterpart (the
    # native tester can only FILTER spread, not raise it) - deliberately
    # python-only now that Nevod leaves the "tester captivity"
    # ([[nevod-leaves-mt5-tester-captivity]]). No-op when max_spread <= 0.
    force_max_spread: bool = False

    # spread_pad_pips (2026-07-25, the original "жёсткий спред" #18): ADD this
    # many synthetic pips ON TOP of every tick's real spread (bid/ask widened by
    # pad/2 each around a fixed mid - fills.pad_spread). Every fill/TP-touch/add-
    # distance/pending-touch pays the extra cost; a round trip pays the full pad.
    # PYTHON-ONLY stress (the MT5 tester can't add spread), PER-CONFIG, default
    # 0.0 = no-op (determinism unchanged). Applied BEFORE force_max_spread, so
    # with both set the effective spread is max(real+pad, max_spread). Unlike
    # force_max_spread this ALWAYS widens, so it can trip the MaxSpread gate more
    # often - that is the honest consequence of a wider spread.
    spread_pad_pips: float = 0.0

    # S_MaxOpenOrders/B_MaxOpenOrders default - the REAL depth limit (how
    # many orders can physically open), independent of mult_stop. mult_stop
    # only caps which lvl value feeds into grid_step_pips()/lot_multiplier()
    # (freezes their tier escalation) - it does NOT stop new levels from
    # opening past it, they just stop growing the step/lot once frozen.
    # Never supervisor-tunable (bridge_apply.mqh doesn't touch it).
    max_open_orders: int = 15

    # --- Т80: basket-depth trigger. NOT AN EA INPUT - see below ---
    # The real Setka v1.43 has NO such behaviour. A run with any of these
    # three set is a NEVOD-ONLY strategy and does NOT claim identity with the
    # real bot (ENGINE_PARITY §7.1's static-vs-adaptive principle):
    # SupervisorConfig.static_engine_settings() ZEROES them, and
    # search_space.setka_incompatibility_reasons() reports them so the card's
    # own mt5_compatible column carries the mark and .set export refuses.
    #
    # close_basket_at_level: when THIS SIDE's basket has reached knee k it is
    # closed at market and the other side is not touched. Depth is counted the
    # same way GridCycleResult.levels counts it - FILLED orders plus
    # fuse-closed ones, NOT pending rungs (_all_order_count() includes rungs
    # and is the ladder CEILING's measure, a different quantity). They must
    # agree, because k is picked from the depth-toxicity table built out of
    # cycles[].levels; measuring the config on one scale and the acceptance
    # on another is how a knee silently means two things.
    close_basket_at_level: int = 0          # 0 = disabled
    # Re-entry gate on the CLOSED side only, armed by such a close. Both may
    # be set; then BOTH must be satisfied (AND) - OR would let the delay cap
    # the retracement instead of adding to it.
    # Hours are counted in the SYMBOL'S OWN TRADING TIME, not wall clock: a
    # gate armed Friday evening would otherwise expire over a dead weekend
    # and hold nothing on Monday - the same silent-hole class T82 just closed.
    reopen_after_depth_close_hours: float = 0.0      # 0 = no delay gate
    # Retracement measured from the CLOSE PRICE, in GRID STEPS of this side
    # (the step already carries the per-symbol normalisation; pips do not
    # transfer between instruments).
    reopen_after_depth_close_steps: float = 0.0      # 0 = no retracement gate

    # T-134: time-decay of the take target. NOT AN EA INPUT - same class as
    # the three Т80 fields above: the real Setka v1.43 has no age-driven
    # take. When a basket's age (from its first knee's open_time, in the
    # symbol's tick clock) reaches take_profit_decay_after_hours, its required
    # take is scaled to (1 - take_profit_decay_frac) of the tier target,
    # floored at breakeven - a stuck-but-shallow basket closes modestly
    # instead of hanging. static_engine_settings() ZEROES both and
    # _incompatibility_items() reports them, exactly like close_basket_at_level.
    take_profit_decay_after_hours: float = 0.0       # 0 = disabled
    take_profit_decay_frac: float = 0.0              # fraction shaved off tier take
    # T-415 (NEVOD-ONLY, 23.09.2026): накопленный своп корзины в линии
    # безубытка. "off" - поведение советника слово в слово (у открытой
    # позиции MT5 отдаёт своп входной сделки нулём, проверено прогоном
    # dda15b8f). "cost_only" - член применяется ТОЛЬКО когда накопленный
    # своп отрицателен, то есть цель уезжает ОТ рынка. "both" - в обе
    # стороны; у стороны с положительным свопом цель поедет НАВСТРЕЧУ
    # рынку и участит брокерский отказ "Invalid stops", который не
    # смоделирован нигде - поэтому both помечен UNVERIFIED (T-415).
    noloss_swap_mode: str = "off"

    # T-151: money-close of the basket. NOT AN EA INPUT - same nevod-only
    # class as close_basket_at_level and the T-134 decay pair above: the
    # real Setka v1.43 has no such behaviour. When this side's basket's
    # floating profit NET of the FULL closing costs (accrued swap to now +
    # entry commission + exit commission, order_cost_usd's exact model)
    # reaches this many account-currency units, the basket is closed at
    # market. The money threshold is inverted to a trigger PRICE once per
    # (basket, calendar day) - see tick_core._money_close_trigger.
    # static_engine_settings() ZEROES it and _incompatibility_items()
    # reports it, exactly like the fields above.
    # T-242 (2026-09-07): the SIGN chooses the lever. X > 0 is a money TAKE
    # (close at net >= X); X < 0 is a money STOP (close at net <= X) and the
    # comparison direction flips - see tick_core._money_close_dir_buy().
    # Before T-242 a negative value was accepted by every validator and did
    # NOT act as a stop: the trigger price landed on the losing side and the
    # ">= trigger" test was true from the first tick, so the basket closed
    # immediately (EURUSD week, X = -50: 58 618 trades against the base's 7).
    close_basket_at_floating_money: float = 0.0      # 0 = off, >0 take, <0 stop

    # --- T-362: close the WHOLE basket once it reaches an AGE. NOT AN EA INPUT ---
    # Same nevod-only class as close_basket_at_floating_money above: the real
    # Setka v1.43 has no age trigger of any kind, so a run with this set is
    # NOT MT5-comparable and static mode disables it outright.
    # Age is CALENDAR hours from the FIRST knee's open_time - the same clock
    # T-134's take decay uses (_decay_deadline), deliberately: two age levers
    # measuring age differently would be a trap for the next reader, and the
    # shared shape also hands the fast engines a ready deadline candidate.
    close_basket_at_age_hours: float = 0.0           # 0 = off

    # --- T-613 stage A: CONDITIONAL falling take tier. NOT AN EA INPUT ---
    # The falling tier (take_proffit_level1/level1_corr chain) applies only
    # while the basket's CALENDAR age (first knee's open_time - the same clock
    # and deadline shape as close_basket_at_age_hours / T-134 decay) exceeds
    # take_proffit_level_age_hours; a younger basket takes the flat take_proffit.
    # take_proffit_level_age_tier picks the old-basket arm: 0 = flat take_proffit
    # even when the age gate fires, 1 = the tier chain. hours <= 0 = lever off =
    # the current behavior, bit for bit.
    take_proffit_level_age_hours: float = 0.0        # 0 = off
    take_proffit_level_age_tier: int = 0             # 0 = flat, 1 = tier when the gate fires

    # --- T-693 note_1129s3design, THE S3 SKILL. NOT AN EA INPUT ---
    # While the JOINT account drawdown (the guard measure, the same source the
    # account guards read) >= dd_lot_stress_percent, multi_lots_level2_corr is
    # multiplied by dd_lot_stress_factor - the deep knees shrink HARDER exactly
    # when the account bleeds. percent <= 0 = off; factor 1.0 = neutral. The
    # per-side route never evaluates the combined drawdown and REFUSES the lever
    # (T-477's own mechanism), the static route switches it off outright.
    dd_lot_stress_percent: float = 0.0
    dd_lot_stress_factor: float = 1.0
    # --- T-693 note_1130s3take, THE S3 TAKE-SIDE FORM. NOT AN EA INPUT ---
    # The same account-stress gate on the TAKE side (the quantization-free knob):
    # while the joint drawdown >= dd_take_stress_percent, the falling take's corr
    # terms are multiplied by dd_take_stress_factor. percent <= 0 = off; 1.0 neutral.
    dd_take_stress_percent: float = 0.0
    dd_take_stress_factor: float = 1.0
    # --- T-693.3 follow-up, THE S3 FLOOR-SIDE FORM (the next iteration after the
    # corr stress proved invisible - the carrier floors the takes where it acts).
    # Under the stress the level3 FIX ITSELF is multiplied by the factor (the floor
    # cuts deeper when the account bleeds - the knob the T-693.3 lesson points at).
    dd_take_floor_stress_percent: float = 0.0
    dd_take_floor_stress_factor: float = 1.0

    # --- T-351: PARTIAL exit from the basket. NOT AN EA INPUT ---
    # Same nevod-only class as everything above: the real Setka v1.43 closes
    # a side whole or not at all. This lever takes the n DEEPEST knees off at
    # market and leaves the rest of the ladder running, so the basket keeps
    # leading its breakeven down instead of being forbidden to wait (the
    # 500-card measurement of 18.09: all nine FULL-exit rules lose on 4 legs
    # of 5 even at ZERO execution cost, because a grid's income is made on
    # the last knees and a rule that forbids waiting switches off the
    # mechanism the grid lives by). static_engine_settings() neutralises all
    # five and search_space._incompatibility_items() reports them, exactly
    # like the T80 trio above.
    #
    # partial_exit_close_deepest is the MASTER SWITCH: 0 means the whole
    # lever is off and every other field here is inert. n > 0 is how many of
    # the deepest knees (by lvl) one drain takes off. A drain that would
    # EMPTY the basket is REFUSED - that is a full ejection under another
    # name, and full ejection is measured elsewhere (T-343).
    partial_exit_close_deepest: int = 0      # 0 = lever OFF
    # Arm 1, DEPTH: drain while this side holds at least this many LIVE
    # knees. Deliberately the LIVE count and NOT GridCycleResult.levels -
    # see tick_core._partial_exit_arms for why the two must differ here.
    partial_exit_at_level: int = 0           # 0 = depth arm off
    # Arm 2, AGE: drain when this many hours have passed since the basket was
    # born or since its last partial exit, whichever is later. Re-anchoring
    # at the exit is what keeps the predicate free of a latch.
    partial_exit_after_hours: float = 0.0    # 0 = age arm off
    # Both arms required (AND) instead of either (OR). With only one arm
    # configured AND can never fire - such a config is simply inert.
    partial_exit_require_both: bool = False
    # Take mode AFTER the first partial exit of a basket: the tier take is
    # scaled by this factor and floored at breakeven - the same shape as the
    # T-134 decay and for the same reason (the exit moves the weighted
    # average, so the old tier target asks for a level the remaining knees
    # no longer justify). 1.0 = keep the tier take, 0.0 = breakeven.
    # THE NEUTRAL VALUE IS 1.0, NOT 0.0 - hence PARTIAL_EXIT_DEFAULTS below,
    # which is what the live-layer refusal and static mode compare against.
    partial_exit_take_factor: float = 1.0

    # --- T-514: SELECTIVE RISK-OFF. NOT AN EA INPUT ---
    # Same nevod-only class as everything above. A causal per-day gate arrives
    # as a list of [start, end) windows (riskoff_windows, GLOBAL - one value for
    # both sides, a sibling of trade_pauses and carried the same way); while the
    # gate is on AND this side's book is HEAVY, the engine performs ONE
    # reaction on this side. The book is heavy when the side's live open volume
    # (sum of lots) is >= riskoff_book_lots; 0.0 means this side is off. The
    # reaction is chosen by riskoff_keep_lots:
    #   keep == 0.0  mode F (flatten): the WHOLE side closes at market, cycle
    #                close_reason "riskoff"; the grid restarts through the
    #                ordinary flat-side flow on the next tick;
    #   keep >  0.0  mode H (drain): the OUTERMOST knees (by level) close until
    #                the open volume is <= keep, never the last order, through
    #                the T-351 drain machinery (so the ladder floor holds and
    #                the adds do not re-buy the knees just sold).
    # The lab computes the lots; the engine only compares them. Defaults are
    # the neutral values: windows empty, both thresholds 0 = lever OFF. The
    # lever needs book > 0 AND at least one window; SupervisorConfig.validate()
    # refuses a half-set config (a silent no-op is what it is there to prevent).
    # static_engine_settings() neutralises all three and
    # search_space._incompatibility_items() reports them. NOT AVAILABLE LIVE.
    riskoff_windows: list = field(default_factory=list)     # [(start, end)] naive, tape clock
    riskoff_book_lots: float = 0.0           # 0 = this side OFF; heavy at open lots >= this
    riskoff_keep_lots: float = 0.0           # 0 = flatten the side; > 0 = drain down to this

    # --- is_vol_valid(): pause after an oversized candle (logic_handler.mqh) ---
    vol_candle_max_size: int = 15         # VolCandleMaxSize, pips; 0 = disabled
    vol_candle_timeframe_minutes: int = 1  # VolCandleTF, default PERIOD_M1
    vol_stop_trade_timing: int = 60       # VolStopTradeTimining, seconds

    # --- Other native gates confirmed disabled (0) at the EA's shipped
    # defaults, implemented as simple checks since they cost nothing when off ---
    min_time_step: int = 0                # MinTimeStep - min seconds between level-adds; 0 = disabled
    pause_on_close_in_sec: int = 0         # PauseOnClose - pause after a cycle close; 0 = disabled
    min_leverage: int = 0                  # MinLeverage; 0 = disabled

    # --- FinalGridDate (final_stop_trading): gates ONLY is_can_open_first_order,
    # never is_can_add_order (see logic_handler.mqh:815 and this project's own
    # "grace period" notes) - the EA's shipped default (2020.12.30) has
    # already passed and would silently block every first order forever, so
    # this MUST be set explicitly by the caller (a np.datetime64/pd.Timestamp)
    # before running anything real. Defaults far-future here purely so
    # existing tests/examples don't need to think about it unless they're
    # specifically testing this gate or doing a real MT5 comparison, where it
    # must be set to match whatever FinalGridDate the MT5 side actually used.
    final_stop_trading: object = None      # None = treated as "unset" (never blocks) - see tick_core.py

    # --- Weekly trade-time window (scheduler.mqh) - the first-order gate
    # (is_trade_time_for_first_order's pre_check_trade_on_week) AND
    # TradePause/NewPositionPause/IntraDay*/CloseAllOrders_EveryDay are ALL
    # implemented (see engine/gating.py: is_trade_time, is_trade_time_for_
    # first_order, is_stop_trade_time, should_force_close_daily) - left
    # empty/disabled below to match the EA's shipped defaults, not because
    # the mechanism is missing. Genuinely out of scope: max_pair_block/
    # currency_block (portfolio-level, meaningless for a single-symbol/
    # single-config simulation).
    trade_start_day: int = 0               # 0=Sunday, matches MQL day-of-week numbering
    trade_start_hour: int = 0
    trade_start_minute: int = 0
    trade_end_day: int = 6                 # 6=Saturday
    trade_end_hour: int = 12
    trade_end_minute: int = 0

    # Remaining scheduler.mqh mechanisms - implemented for completeness (per
    # the user's 2026-07-05 "no more surprises" audit request) but left
    # empty/disabled by default, matching the EA's shipped defaults exactly
    # (confirmed: all-MIN_DATE / all-zero sentinels in defines_init_scheduler()).
    # Each is a list instead of 10 numbered MQL inputs - functionally
    # identical, just not artificially capped at 10 and easier to construct.
    #
    # "Pause" style (blocks during the window) - gates BOTH first orders and
    # adds, same as TradePause in the real EA:
    trade_pauses: list = field(default_factory=list)          # TradePause{1-10}Start/End: (start, end) datetime pairs
    # "Pause" style, first-orders only (NewPositionPause{1-10}):
    new_position_pauses: list = field(default_factory=list)   # (start, end) datetime pairs
    # "Permit" style (only allowed to open a NEW cycle inside one of these
    # daily windows, when non-empty) - IntraDay{1-10}*Hour/Minute:
    intraday_first_order_windows: list = field(default_factory=list)  # (start_h, start_m, end_h, end_m)
    # "Pause" style daily window, gates both first orders and adds -
    # IntraDayStopTrade{1-10}*Hour/Minute:
    intraday_stop_trade_windows: list = field(default_factory=list)  # (start_h, start_m, end_h, end_m)
    # Forces a close of the whole basket once per day at this time -
    # CloseAllOrders_EveryDay_Hour/Minute. None = disabled.
    close_all_orders_daily_time: tuple | None = None  # (hour, minute)

    def __post_init__(self):
        # Pre-parse pause bounds to np.datetime64 ONCE. They arrive as ISO
        # strings (the cfg carry) or np.datetime64 (the converter);
        # gating.is_within_any_pause runs on (nearly) every gated tick and was
        # the op_stop hot path's #1 self-time cost - py-spy 2026-07-21 measured
        # 27% ENTIRELY from re-parsing these CONSTANT bounds every call (a
        # config with even out-of-window pause intervals paid it per tick,
        # amplified by the candidate search's growing gate-eval count). Parsed
        # once here, the gate becomes a bare datetime64 comparison. Idempotent
        # (np.datetime64 of a datetime64 is a no-op), so dataclasses.replace()
        # re-running __post_init__ is harmless.
        if self.trade_pauses:
            self.trade_pauses = [(np.datetime64(s), np.datetime64(e))
                                 for s, e in self.trade_pauses]
        if self.new_position_pauses:
            self.new_position_pauses = [(np.datetime64(s), np.datetime64(e))
                                        for s, e in self.new_position_pauses]
        # T-514: the risk-off windows are parsed ONCE into a sorted, merged,
        # bisect-able WindowList (engine/riskoff.py). Idempotent and
        # identity-preserving: dataclasses.replace() - which every schedule row
        # change performs on the settings - passes the SAME WindowList through,
        # so its compiled lookup is never rebuilt. A malformed list raises here,
        # at construction, naming the window; SupervisorConfig.validate() says
        # the same thing earlier and in an operator's words.
        if self.riskoff_windows:
            self.riskoff_windows = normalize_windows(self.riskoff_windows)

    # bridge_apply.mqh's per-field acceptance ranges: an override OUTSIDE its
    # range is log_rejected and the CURRENT value keeps - the EA never clamps.
    # (Native .set inputs are looser still: defines.mqh bounds none of these
    # from above at all - :546/:627 check only `== 0 || >= MinLot`, and :547
    # is even a tautology. See apply_supervisor_overrides / core #108.)
    _SUP_FIELD_RANGES = {
        "grid_step": (SUP_MIN_GRID_STEP_PIPS, SUP_MAX_GRID_STEP_PIPS),
        "take_proffit": (SUP_MIN_TAKE_PROFFIT_PIPS, SUP_MAX_TAKE_PROFFIT_PIPS),
        "mult_stop": (SUP_MIN_MULT_STOP, SUP_MAX_MULT_STOP),
        "multi_lots_factor": (SUP_MIN_MULTI_LOTS_FACTOR, SUP_MAX_MULTI_LOTS_FACTOR),
        "max_lot": (SUP_MIN_MAX_LOT_COEF, SUP_MAX_MAX_LOT_COEF),
    }

    def apply_supervisor_overrides(self, fields: dict) -> "EngineSettings":
        """bridge_apply.mqh's ACTUAL semantics for a supervisor override row:
        each tiered field is accepted only inside its SUP_MIN/MAX range;
        an out-of-range value is REJECTED and the current value keeps
        (bridge_apply.mqh:86-90 - `if (in range) settings.max_lot = v; else
        log_rejected(...)`). The old model CLAMPED instead, which is how a
        .set-native MaxLotCoef=100 riding the schedule transport got squeezed
        to 50 and NZDCAD_s0's levels 10-11 opened at 0.5 lots against MT5's
        1.0 - the guard-cliff divergence of core #108 UPDATE 23/34. With the
        base settings now carrying the .set's own values (base_engine_
        settings), a rejected row falls back to exactly what the live EA
        would keep: the native input.

        Non-tiered fields (open_positions/open_first_order/...) pass through
        untouched, same as before."""
        accepted = {}
        for k, v in fields.items():
            rng = self._SUP_FIELD_RANGES.get(k)
            if rng is not None and not (rng[0] <= v <= rng[1]):
                continue  # bridge_apply.mqh:90 log_rejected - keep current
            accepted[k] = v
        if not accepted:
            return self
        return replace(self, **accepted)

    def clamp_supervisor_fields(self) -> "EngineSettings":
        """Applies bridge_apply.mqh's RANGES as a clamp - for OPTIMIZER
        candidate configs only (from_supervisor_config/margin_check), where
        squeezing a stray trial value into range is this project's own
        deliberate budget-saving choice. NOT for schedule rows or .set-derived
        values: the EA rejects-keeping-current (apply_supervisor_overrides)
        for bridge commands and bounds native inputs not at all, so routing
        a .set value through this clamp silently rewrites the preset (the
        core #108 UPDATE 34 max_lot bug).

        Also clamps `lots` to SUP_MIN/MAX_LOTS (2026-07-15) - NOT an EA
        mirror (see that constant's own comment), this project's own
        safety ceiling, added here because from_supervisor_config() (the
        one real construction path for a candidate config) already calls
        this method, so it's one clamp call sites don't need to remember
        separately."""
        return replace(
            self,
            grid_step=int(_clamp(self.grid_step, SUP_MIN_GRID_STEP_PIPS, SUP_MAX_GRID_STEP_PIPS)),
            take_proffit=int(_clamp(self.take_proffit, SUP_MIN_TAKE_PROFFIT_PIPS, SUP_MAX_TAKE_PROFFIT_PIPS)),
            mult_stop=int(_clamp(self.mult_stop, SUP_MIN_MULT_STOP, SUP_MAX_MULT_STOP)),
            multi_lots_factor=_clamp(self.multi_lots_factor, SUP_MIN_MULTI_LOTS_FACTOR, SUP_MAX_MULTI_LOTS_FACTOR),
            max_lot=_clamp(self.max_lot, SUP_MIN_MAX_LOT_COEF, SUP_MAX_MAX_LOT_COEF),
            lots=_clamp(self.lots, SUP_MIN_LOTS, SUP_MAX_LOTS),
        )

    @classmethod
    def from_supervisor_config(
        cls,
        grid_step_pips: int,
        take_proffit_pips: int,
        mult_stop: int,
        multi_lots_factor: float,
        max_lot: float,
        **overrides,
    ) -> "EngineSettings":
        """The only place a candidate (e.g. an optuna trial's) SupervisorConfig
        should be turned into an EngineSettings - mirrors bridge_apply.mqh's
        five-field override exactly, everything else stays at the real EA
        default declared above unless explicitly passed in **overrides."""
        settings = cls(
            grid_step=grid_step_pips,
            take_proffit=take_proffit_pips,
            mult_stop=mult_stop,
            multi_lots_factor=multi_lots_factor,
            max_lot=max_lot,
            **overrides,
        )
        return settings.clamp_supervisor_fields()


# T-351: the partial-exit lever's five fields WITH their neutral values, in
# one place. A tuple of names would not do: partial_exit_take_factor is
# neutral at 1.0, so "is it set?" cannot be spelled by truthiness the way the
# T80, T-134 and T-151 levers allow. Consumers: the live-layer refusal in
# live.engine_live, SupervisorConfig.static_engine_settings() and
# search_space._incompatibility_items().
PARTIAL_EXIT_DEFAULTS = {
    "partial_exit_close_deepest": 0,
    "partial_exit_at_level": 0,
    "partial_exit_after_hours": 0.0,
    "partial_exit_require_both": False,
    "partial_exit_take_factor": 1.0,
}


def partial_exit_fields_set(settings) -> list:
    """Names of the partial-exit fields that differ from their neutral value
    on the given settings. An empty list means the lever is provably inert."""
    return [name for name, neutral in PARTIAL_EXIT_DEFAULTS.items()
            if getattr(settings, name, neutral) != neutral]


# T-514: the risk-off lever's three fields WITH their neutral values - the one
# place the live-layer refusal (live.engine_live), static mode
# (SupervisorConfig.static_engine_settings) and the incompatibility report
# (search_space) compare against. A list default cannot sit in a plain dict
# comparison with `!=` the way the numbers do, hence riskoff_fields_set below.
RISKOFF_DEFAULTS = {
    "riskoff_windows": [],
    "riskoff_book_lots": 0.0,
    "riskoff_keep_lots": 0.0,
}


def riskoff_fields_set(settings) -> list:
    """Names of the risk-off fields that differ from their neutral value on the
    given settings. An empty list means the lever is provably inert. getattr
    with the neutral as default: settings unpickled from a checkpoint written
    before the lever existed simply lack the attribute."""
    return [name for name, neutral in RISKOFF_DEFAULTS.items()
            if getattr(settings, name, neutral) != neutral]
