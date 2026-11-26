# -*- coding: utf-8 -*-
"""B1 (ROADMAP.md, rescoped 2026-07-12): generalizes run_portfolio()'s leg
construction from CATALOG configs (plain SupervisorConfig field dicts,
config.TUNABLE_FIELDS shape - what catalog/store.py::RunCatalog actually
stores in doc["config"]) instead of hand-written .set files parsed via
set_converter.convert_file(). scripts/multicur_report.py::build_legs() is
the manual, hand-curated 6-symbol precedent this generalizes; that script
is left untouched (it is still the production report path for Старик's
specific basket) - this module is the NEW path for "any N configs the
catalog already has."

Two independent pieces:

- conversion_rule_for_currency(): derives a leg's currency-conversion feed
  purely from SymbolSpec.currency_profit (symbol_spec.py) - a small,
  currency-KEYED table of the standard FX quoting convention (EUR/GBP/AUD/
  NZD quote directly as XXXUSD; JPY/CAD/CHF quote inverted as USDXXX),
  replacing multicur_report.py's CONVERSIONS dict (which only ever covered
  the 6 symbols that script happened to use). An unrecognized profit
  currency raises immediately (this project's "typo guard"/"raise before
  silently doing the wrong thing" convention - see search_space.py's own
  unknown-active-field guard) rather than guessing a conversion pair that
  might not even exist at this broker.

- build_legs_from_configs(): SupervisorConfig -> PortfolioLeg, reusing the
  EXACT engine-construction path loadtest/supervisor_worker.py's
  run_one_trial() uses and has been validated against (the fast optimizer's
  own trial path) - config.SupervisorConfig.base_engine_settings() (which
  wraps per_side_engine_overrides + global_static_overrides, pulled out of
  run_one_trial's own local closure for this reuse) plus the regime
  SCHEDULE from precompute_backtest_overrides.build_schedule_rows(). The
  one deliberate difference from run_one_trial: engines here are built as
  engine.tick_core.TickGridEngine (the SLOW reference engine), not
  engine.tick_core_fast.VectorizedTickGridEngine - run_portfolio() is
  explicitly the slow per-tick reference driver (see addon_grids.py's
  make_engine_pair docstring: deferred start_time and the portfolio
  driver's per-tick account hooks are TickGridEngine-only, PLAN_CORE §2),
  same engine class every existing run_portfolio() caller in this codebase
  already uses (make_engine_pair, run_addon_experiment, every
  tests/test_portfolio.py / test_basket_seismo.py fixture).

This module is a pure config-in/legs-out function: it does not know about
RunCatalog at all (the caller pulls SupervisorConfig objects out of catalog
documents - doc["config"] dict -> SupervisorConfig(**fields) - before
calling in). That keeps it testable with hand-built SupervisorConfig
objects and reusable outside a catalog-backed workflow entirely.

leg_factory_from_configs() adapts build_legs_from_configs() to
basket_seismo.py's LegFactory shape (Callable[[set[str] | None],
list[PortfolioLeg]]) so basket_leave_one_out() can be driven by a REAL
catalog-backed basket - basket_seismo.py's own module docstring names this
exact module as "B1... becomes one possible factory implementation" once
it existed.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .basket_seismo import LegFactory
    from .config import SupervisorConfig
    from .engine.portfolio import PortfolioLeg

# Standard FX quoting convention (symbol_spec.SymbolSpec.currency_profit ->
# conversion pair + inverse flag). Direct-quoted currencies are traded as
# XXXUSD (the feed already reports USD per unit of the profit currency);
# inverse-quoted currencies are traded as USDXXX (the feed reports units of
# the profit currency per USD, so the conversion divides - see
# engine/portfolio.py::ConversionFeed's own inverse= docstring). This is a
# quoting-CONVENTION table, not a symbol whitelist - it covers any future
# symbol whose profit currency is one of these, not just the 6 pairs
# multicur_report.py's old CONVERSIONS dict happened to hand-pick.
_DIRECT_QUOTED = {"EUR", "GBP", "AUD", "NZD"}   # -> f"{ccy}USD", inverse=False
_INVERSE_QUOTED = {"JPY", "CAD", "CHF"}         # -> f"USD{ccy}", inverse=True


def conversion_rule_for_currency(currency_profit: str) -> tuple[str, bool] | None:
    """None = the leg's profit currency IS the account currency (USD) -
    no conversion needed, engines run in USD units directly (native_units=
    False, matching make_engine_pair's own EURUSD/XAUUSD path). Otherwise
    (conversion_symbol, inverse) - feed engine.portfolio.ConversionFeed
    exactly as its own docstring specifies. Raises ValueError for any
    currency not in the standard-quoting tables above (deliberately loud -
    a silently-guessed conversion pair could easily not exist at this
    broker, or exist with the opposite quoting convention, and would
    misprice every cross/JPY-style leg's P&L without any visible error)."""
    if currency_profit == "USD":
        return None
    if currency_profit in _DIRECT_QUOTED:
        return (f"{currency_profit}USD", False)
    if currency_profit in _INVERSE_QUOTED:
        return (f"USD{currency_profit}", True)
    raise ValueError(
        f"conversion_rule_for_currency: no quoting rule for profit currency "
        f"{currency_profit!r} - add it to basket_builder.py's _DIRECT_QUOTED/"
        f"_INVERSE_QUOTED tables (confirm the broker's actual quoting "
        f"convention first) or build this leg's ConversionFeed by hand"
    )


def build_legs_from_configs(
    configs: dict[str, "SupervisorConfig"],
    date_from: datetime,
    date_to: datetime,
    *,
    leverage: int = 500,
    grace_period_days: int = 21,
    lookback_bars: int = 400,
    enable_costs: bool = True,
    collect_float_curve: bool = False,
    require_cache: bool = True,
    static_mode: bool = False,
) -> list["PortfolioLeg"]:
    """One PortfolioLeg per (symbol, SupervisorConfig), ready for
    engine.portfolio.run_portfolio(). Pure config-in/legs-out - the caller
    is responsible for pulling SupervisorConfig objects out of a RunCatalog
    document (doc["config"]) beforehand; this function has no idea what a
    RunCatalog is (see module docstring).

    date_from/date_to: the window CYCLES ARE JUDGED over, exactly as
    loadtest/supervisor_worker.py::run_one_trial() defines it -
    final_stop_trading is set to date_to (never the grace-extended fetch
    window). grace_period_days: extra tick/bar history fetched PAST date_to
    so a grid still open at date_to gets to play out naturally instead of
    being judged mid-cycle - same reasoning as run_one_trial.

    leverage: this project's standing testing requirement is 1:500, not
    MT5's 1:100 default (see the account_leverage passed to every engine).

    enable_costs (default True, UNLIKE run_one_trial's default False): a
    basket run is a report/analysis artifact by construction (this is what
    scripts/multicur_report.py's make_engine_pair(costs=True) already
    defaults to for every existing run_portfolio() caller) - the fast
    optimizer's own default of "off unless a trial opts in" doesn't apply
    here, there is no cheap/expensive trial tradeoff to protect.

    require_cache (default True, like multicur_report.py's own workflow):
    ticks/bars must already be cached on disk - this function never opens
    an MT5 connection itself (no mt5_feed.connect() anywhere below), so a
    missing cache raises tick_cache.CacheMiss with a clear message instead
    of silently blocking on a live fetch mid-basket-build. Pass False (and
    make sure mt5_feed is already connected) to allow an on-demand fetch.

    account_guards: ALWAYS wired in via cfg.account_guards() - unlike
    run_one_trial (which runs each side independently and has no combined
    floating P&L to evaluate guards against), run_portfolio() genuinely
    puts both sides of a leg on one shared account, so there is no reason
    to leave this basket-level protection disabled the way the single-side
    fast-trial path has to.

    static_mode (task #62/#96 follow-up, 2026-07-18 - see ENGINE_PARITY.md's
    static-vs-adaptive principle): when True, legs are built WITHOUT a
    RegimeTracker/SettingsSchedule at all - build_schedule_rows() and
    policy.build_overrides() are never called, so the ATR-driven vol_ratio
    grid_step/take_proffit/multi_lots_factor rescaling (and the ADX trend
    kill-switch) are structurally unreachable, not just numerically pinned.
    Engines use SupervisorConfig.static_engine_settings() instead - the
    config's own *_base_pips_{side}/*_base_{side} fields taken directly, the
    same values a real .set export would carry. Requires
    cfg.use_adx_gate=False and cfg.use_probe=False for every config (raises
    ValueError otherwise - those are ALSO Nevod-only mechanisms with no real
    .set counterpart, silently ignoring a caller's True here would be the
    same class of bug this mode exists to prevent)."""
    from . import symbol_spec, tick_cache
    from .addon_grids import resolve_filter_bars
    from .engine.fills import ExecutionDelayModel
    from .engine.portfolio import ConversionFeed, PortfolioLeg
    from .engine.schedule import SettingsSchedule
    from .engine.tick_core import GateTimers, TickGridEngine
    from .precompute_backtest_overrides import _TF_MINUTES, build_schedule_rows

    import numpy as np

    if not configs:
        raise ValueError("build_legs_from_configs needs at least one (symbol, SupervisorConfig)")

    fetch_date_to = date_to + timedelta(days=grace_period_days) if grace_period_days > 0 else date_to
    final_stop_trading = np.datetime64(date_to.isoformat())

    # memoized per SYMBOL (not per leg) - a JPY/CAD leg and its own
    # conversion feed (USDJPY/USDCAD) can legitimately both appear, and two
    # legs sharing one conversion pair (EURJPY + USDJPY, like multicur_
    # report.py's basket) must not fetch/mmap the same tape twice.
    tick_frames: dict[str, object] = {}

    def ticks_of(sym: str):
        if sym not in tick_frames:
            tick_frames[sym] = tick_cache.load_or_fetch_mmap(
                sym, date_from, fetch_date_to, require_cache=require_cache)
        return tick_frames[sym]

    legs: list[PortfolioLeg] = []
    for symbol in sorted(configs):
        cfg = configs[symbol]
        if cfg.symbol != symbol:
            raise ValueError(
                f"configs[{symbol!r}].symbol == {cfg.symbol!r} - the dict key and the "
                f"config's own symbol field must agree (a mismatch here is almost "
                f"always a copy-paste bug turning a catalog document's config into "
                f"a SupervisorConfig under the wrong key)"
            )
        if static_mode and (cfg.use_adx_gate or cfg.use_probe):
            raise ValueError(
                f"configs[{symbol!r}]: static_mode=True requires use_adx_gate=False and "
                f"use_probe=False - both are Nevod-only mechanisms with no real .set "
                f"counterpart, same as the vol_ratio rescaling static_mode exists to "
                f"avoid; silently overriding them here would defeat the point of this mode"
            )

        pip_size = tick_cache.load_pip_size(symbol)
        ticks = ticks_of(symbol)

        rows = None
        if not static_mode:
            lookback_start = date_from - timedelta(minutes=_TF_MINUTES[cfg.timeframe] * lookback_bars)
            bars = tick_cache.load_or_fetch_rates(
                symbol, cfg.timeframe, lookback_start, fetch_date_to, require_cache=require_cache)
            rows = build_schedule_rows(cfg, bars, pip_size)

        spec = symbol_spec.load(symbol)
        rule = conversion_rule_for_currency(spec.currency_profit)
        native_units = rule is not None
        contract = spec.contract_size if native_units else spec.usd_per_unit_per_lot
        engine_extra = {} if symbol == "EURUSD" else {"point_size": spec.point}
        cost_kw = {}
        if enable_costs:
            cost_kw["swap_settings"] = spec.swap_settings()
            cost_kw["commission_settings"] = spec.commission_settings()

        # cfg.candle_filter_tf_minutes, NOT a hardcoded 1 (task #105,
        # 2026-07-19): a leg whose .set declares OpenFirstOrderTF != M1 was
        # silently filtered on M1 bars here - the same wrong-timeframe class
        # as the VolCandleTF/EURCHF incident (run_one_trial's own call was
        # already fixed by the 2026-07-19 field audit; this one wasn't).
        # SOURCE (core #108, 2026-07-22): MT5's own M1 series - see
        # addon_grids.resolve_filter_bars. Same require_cache discipline as
        # the tick/bar loads above: this function never opens MT5 itself.
        first_order_bars = (resolve_filter_bars(symbol, cfg.candle_filter_tf_minutes,
                                                date_from, fetch_date_to, ticks=ticks,
                                                require_cache=require_cache)
                            if cfg.candles_for_open_first_order != 0 else None)

        gates = GateTimers()  # one EA instance's file-scope timers - per LEG, never shared across legs

        def make(side_name: str, is_buy: bool, cfg_side: str) -> TickGridEngine:
            if static_mode:
                base = cfg.static_engine_settings(cfg_side, final_stop_trading)
                schedule = None
            else:
                base = cfg.base_engine_settings(cfg_side, final_stop_trading)
                schedule = SettingsSchedule(base, rows, side=side_name)
            return TickGridEngine(
                base, pip_size=pip_size, contract_size=contract, is_buy=is_buy,
                delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                account_leverage=leverage, shared_gates=gates,
                margin_hedged=spec.margin_hedged or None,
                schedule=schedule, collect_float_curve=collect_float_curve,
                first_order_bars=first_order_bars,
                trade_closed_windows=symbol_spec.trade_closed_windows(spec),
                **engine_extra, **cost_kw,
            )

        short_engine = make("short", False, "sell")
        long_engine = make("long", True, "buy")

        feed = None
        if rule is not None:
            conv_symbol, inverse = rule
            feed = ConversionFeed(ticks=ticks_of(conv_symbol), inverse=inverse)

        # Margin-currency feed (task #62/#65 core fix, 2026-07-18) -
        # SEPARATE from the profit feed above: real MT5 margin converts
        # through the symbol's MARGIN currency (its BASE currency, e.g.
        # GBP for GBPJPY - spec.currency_margin, fetched live from the
        # broker), not its profit/quote currency (JPY). Reuses the exact
        # same quoting-convention table as the profit rule, just keyed on
        # a different currency - conversion_rule_for_currency(None) when
        # margin currency IS USD, matching the profit path's own "no
        # conversion needed" case. See engine/portfolio.py's
        # PortfolioLeg.margin_conversion docstring for the incident this
        # closes (a live GBPJPY A/B probe found the OLD code - reusing
        # the profit feed for margin too - off by ~190x for this pair).
        #
        # ONLY built when `rule is not None` (a profit feed IS attached,
        # native_units=True): a native_units=False leg (currency_profit==
        # "USD", e.g. EURUSD) never calls _prepare_conversion at all (see
        # run_portfolio's own `if leg.conversion is not None:` gate) - its
        # margin_hedged is used exactly as spec-fetched, a SEPARATE,
        # already-bit-exact-verified-for-months code path this fix does
        # NOT touch (that pair's own margin currency, EUR, differs from
        # USD too - but changing how THAT case is handled needs its own
        # dedicated live-MT5 verification, deliberately out of scope
        # here).
        margin_feed = None
        if rule is not None:
            margin_rule = conversion_rule_for_currency(spec.currency_margin)
            if margin_rule is not None:
                margin_conv_symbol, margin_inverse = margin_rule
                margin_feed = ConversionFeed(ticks=ticks_of(margin_conv_symbol), inverse=margin_inverse)

        legs.append(PortfolioLeg(
            symbol=symbol, short_engine=short_engine, long_engine=long_engine,
            ticks=ticks, account_guards=cfg.account_guards(), conversion=feed,
            margin_conversion=margin_feed,
        ))

    return legs


def leg_factory_from_configs(
    configs: dict[str, "SupervisorConfig"],
    date_from: datetime,
    date_to: datetime,
    **build_kwargs,
) -> "LegFactory":
    """Adapts build_legs_from_configs() to basket_seismo.py's LegFactory
    signature (Callable[[set[str] | None], list[PortfolioLeg]]) - that
    module's own docstring names this exact function as "B1... becomes one
    possible factory implementation" once it existed. Each call to the
    returned callable rebuilds FRESH engines from `configs` filtered by the
    excluded symbols (required: engines are stateful, basket_leave_one_out()
    needs N+1 independent runs - see basket_seismo.py's module docstring
    for why a factory rather than a catalog-query interface).

    collect_float_curve is forced True regardless of build_kwargs -
    basket_seismo.joint_hourly_curves() reads the dense per-tick floating_
    pnl_curve after the run and has nothing to read otherwise."""
    build_kwargs = dict(build_kwargs)
    build_kwargs["collect_float_curve"] = True

    def _build(exclude: set[str] | None) -> list["PortfolioLeg"]:
        exclude = exclude or set()
        subset = {sym: cfg for sym, cfg in configs.items() if sym not in exclude}
        return build_legs_from_configs(subset, date_from, date_to, **build_kwargs)

    return _build
