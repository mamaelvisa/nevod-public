# -*- coding: utf-8 -*-
"""F1 (ROADMAP.md, 2026-07-12): trading-block-window optimizer for a basket -
search for a no-trade SCHEDULE (which weekdays/hours block new trades) that
minimizes drawdown and maximizes profit, as an OPTIMIZATION TARGET rather
than a realism-simulation knob (the outage-model fields elsewhere in this
project simulate broker-side downtime; the fields tuned here are the EA's
OWN gating inputs - a real lever an operator can arm in a live .set file).

Architecturally this is black_sheep_reopt.py (B4) with the axis swapped: a
real in-process Optuna search over a SUBSET of SupervisorConfig fields,
holding every other field fixed, scored by re-running the WHOLE basket
through basket_builder.build_legs_from_configs() + engine.portfolio.
run_portfolio() (never a single leg in isolation - see that module's own
docstring for why: the point is whether the GROUP's joint curve gets safer,
not whether one leg looks better alone). What is DIFFERENT from B4:

  - the sampled fields are the trade-window GATING fields (config.py's
    trade_start_day/hour/minute + trade_end_day/hour/minute, and the
    intraday_first_order_window{N}/intraday_stop_trade_window{N} families,
    N in 1..10 - see config.py's own docstrings for what each family gates
    and engine/gating.py's is_within_weekly_trade_window/is_trade_time_for_
    first_order/is_stop_trade_time for how the engine actually applies
    them), not a leg's grid geometry.
  - the fields are applied to a caller-chosen SET of legs (`apply_to`,
    default: every leg in `configs`), not exactly one "black sheep".
  - ONE shared schedule is searched per trial, not independent per-leg
    schedules - see "SHARED SCHEDULE" below for why and how.
  - single-objective (recovery_factor) - no second "seismo score" axis, see
    "OBJECTIVE" below for why B4's two-axis "rescued" verdict doesn't apply
    here.

DEFAULT BLOCK-FIELDS SUBSET (judgment call, 2026-07-12 - flag for review):
DEFAULT_BLOCK_FIELDS = the 6 weekly-window fields (trade_start_day/hour/
minute, trade_end_day/hour/minute) + ONE intraday_stop_trade_window slot
(window1_{start,end}_{hour,minute}) = 10 dimensions. Reasoning:
  1. The FULL catalog of window-style fields is 86 dimensions (6 weekly +
     2 families x 10 slots x 4 sub-fields - see ALLOWED_BLOCK_FIELDS below).
     Sampling all of it by default would make Optuna's job intractable for
     the "n_trials in the tens/low hundreds" budget this module is built
     for - the same "2-4 fields is the real-campaign norm" observation
     search_space.py's own docstring makes for the grid-geometry fields
     applies here too. config.py's own comment on the 10-slot expansion
     also notes real .set files "almost never use more than 1-2" window
     slots per family - spending default budget on slots 2-10 would search
     a corner of the space the original author's own usage pattern says is
     rarely armed.
  2. The weekly window is the coarsest, cheapest-to-reason-about block
     (day-of-week resolution, 6 ints) and is exactly what the acceptance
     scenario's own phrasing ("which hours/DAYS block new trades") calls
     out - always included by default.
  3. Between the two intraday families, intraday_stop_trade is the more
     literal fit for "block new trades AND minimize drawdown": engine/
     gating.py's is_stop_trade_time() gates BOTH new cycles and grid ADDS
     during the window ("pause" style), while intraday_first_order's
     is_trade_time_for_first_order() only ever blocks NEW cycles - an
     existing grid keeps adding right through a first-order-only window.
     Since the objective is DD-minimizing, the strictly stronger blocking
     mechanic (stop_trade) is the better default; the first-order family
     is still fully reachable by passing a different `block_fields` tuple.
Callers who want a bigger/different search just pass their own
`block_fields` tuple (any subset of ALLOWED_BLOCK_FIELDS) - nothing in the
search machinery itself hardwires the 10-field default.

SHARED SCHEDULE, NOT PER-LEG (judgment call, 2026-07-12 - flag for review):
"search for a no-trade SCHEDULE" (ROADMAP.md's F1 wording, singular) reads
as one account-wide blocking calendar, not len(apply_to) independently
sampled schedules - and the window fields are already framed in this
project as broker/session-hours mechanics (config.py's own docstrings),
which are naturally account-wide, not per-symbol. This module therefore
samples EACH block field ONCE per trial and applies the SAME value to
every leg named in `apply_to`, relying on a real Optuna mechanic rather
than hand-rolled plumbing: search_space.py's suggest_config() names its
trial.suggest_*() calls after the BARE field name (e.g. "trade_start_day",
not "EURUSD.trade_start_day" - see that module's _suggest_one()), and
Optuna's Trial.suggest_*() is idempotent within one trial - calling it
twice with the SAME name and a matching distribution returns the value
already cached on the trial instead of resampling (this is a real,
documented Optuna mechanic that conditional/dynamic search spaces rely on;
confirmed directly against the optuna version pinned in this project's
environment before relying on it here, not assumed from memory - see this
module's test file for the same check reused as a regression guard). So
calling suggest_config() once per leg in `apply_to`, all with the same
active_fields=block_fields, naturally yields IDENTICAL values on every leg
for free. This is only safe because search_space.py's _bounds_for()
returns the SAME (lo, hi) for every block-window field regardless of
symbol (the hour/minute/day suffix fallback - no SEARCH_BAND/AUTHOR_RANGES
entry exists for any of these fields, confirmed by reading _bounds_for's
own lookup chain) - ALLOWED_BLOCK_FIELDS below exists precisely to stop a
caller from passing a symbol-DEPENDENT field (e.g. a pip-denominated
geometry field) into this shared-value trick, where it would silently
sample leg 2's value using leg 1's bounds instead of raising.
This design does NOT support "block EURUSD Mon-Wed but block XAUUSD
Thu-Fri" in one search - that would need per-leg-namespaced
trial.suggest_*() calls, a real, deliberately out-of-scope extension. The
acceptance scenario asks for a basket-wide schedule, not per-symbol ones;
a caller who genuinely wants independent per-leg schedules can call this
function once per leg with apply_to={that one symbol} instead.

OBJECTIVE (judgment call, 2026-07-12 - flag for review): recovery_factor
(report.compute_metrics()'s net_profit / max balance drawdown, over
basket_seismo.joint_cycles()'s pooled closed-cycle list) - the SAME primary
objective black_sheep_reopt.py uses, for the SAME underlying reason
(multicur_report.py's own "basket joint profitability" convention: compute_
metrics(joint_cycles(results), reference_deposit=deposit), no floating
curve). Here it is an even more literal fit than in B4: recovery_factor
already IS a DD-penalized profit ratio (net_profit / drawdown) - exactly
"minimize DD, maximize profit" collapsed into the one number this codebase
already treats as its basket-profitability figure, no new blend to invent
(the task's own instruction: "reuse compute_metrics()/joint_cycles(), don't
invent new metric math"). Unlike B4, this module does NOT also report
joint_seismo_score() as a second axis: B4 needed two axes because a leg
"looking better alone" is a real risk distinct from the group's danger
score; here there is no such second concern in the acceptance scenario's
own wording ("minimizes DD and maximizes profit" - one combined goal, and
recovery_factor already is that combination). Skipping it also means
collect_float_curve stays at build_legs_from_configs()'s cheap default
(False) - joint_seismo_score() is the only consumer of that dense per-tick
curve (basket_seismo.py's own docstring), and this module's search space
(potentially every leg in the basket, not one black sheep) is a bigger
per-trial multiplier on that cost than B4's single-leg search ever was, so
avoiding it here is a real cost saving, not just tidiness. A future caller
who wants the seismo cross-check can still request it by hand on the
returned best/baseline configs via basket_seismo.joint_seismo_score().

trades==0 is a dead config (heavily penalized, not just ignored) - a
schedule that blocks trading into oblivion trivially "minimizes drawdown"
by never opening anything, and must never look attractive to the sampler;
same _objective_value shape as black_sheep_reopt.py's own (duplicated here
as a small one-line-per-branch helper rather than imported across sibling
modules, matching that module's own precedent of duplicating _config_dict
instead of importing it from optimize_supervisor_config_fast.py).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import optuna

from .basket_builder import build_legs_from_configs
from .basket_seismo import joint_cycles
from .config import TUNABLE_FIELDS
from .engine.portfolio import run_portfolio
from .report import compute_metrics
from .search_space import suggest_config

if TYPE_CHECKING:
    from .config import SupervisorConfig

optuna.logging.set_verbosity(optuna.logging.WARNING)

# The 6 weekly-window fields (config.py: trade_start_day/hour/minute,
# trade_end_day/hour/minute - engine/gating.py's is_within_weekly_trade_
# window). Symbol-independent bounds (search_space.py's _bounds_for() falls
# back to the plain day/hour/minute suffix ranges for all of these - no
# AUTHOR_RANGES/SEARCH_BAND entry exists for them), which is what makes the
# SHARED SCHEDULE trick (module docstring) safe to use on this set.
_WEEKLY_WINDOW_FIELDS = (
    "trade_start_day", "trade_start_hour", "trade_start_minute",
    "trade_end_day", "trade_end_hour", "trade_end_minute",
)

# Mirrors config.py's own _INTRADAY_WINDOW_FIELDS generator (NOT imported
# directly - that is a private module-level constant of config.py; mirrored
# here rather than reaching into another module's underscore name, the same
# one-line-duplicate discipline black_sheep_reopt.py's _config_dict already
# established). All 10 slots of both families - see config.py's own comment
# on why the dataclass carries all 10 rather than 2 (2026-07-12 expansion).
_INTRADAY_WINDOW_FIELDS = tuple(
    f"{family}_window{n}_{suffix}"
    for family in ("intraday_first_order", "intraday_stop_trade")
    for n in range(1, 11)
    for suffix in ("start_hour", "start_minute", "end_hour", "end_minute")
)

# Every field this module is allowed to put in `block_fields` - see module
# docstring's SHARED SCHEDULE section for why this whitelist exists (bounds
# must be symbol-independent for the shared-value trick to be safe).
ALLOWED_BLOCK_FIELDS = frozenset(_WEEKLY_WINDOW_FIELDS + _INTRADAY_WINDOW_FIELDS)

# See module docstring's DEFAULT BLOCK-FIELDS SUBSET section for the full
# reasoning: weekly window (always) + intraday_stop_trade slot 1 (the
# stronger of the two intraday blocking mechanics - gates adds too, not
# just new cycles).
DEFAULT_BLOCK_FIELDS = _WEEKLY_WINDOW_FIELDS + (
    "intraday_stop_trade_window1_start_hour",
    "intraday_stop_trade_window1_start_minute",
    "intraday_stop_trade_window1_end_hour",
    "intraday_stop_trade_window1_end_minute",
)


def _config_dict(cfg: "SupervisorConfig") -> dict:
    """TUNABLE_FIELDS-shaped dict - see black_sheep_reopt.py's own
    _config_dict for why this is duplicated rather than imported."""
    return {f: getattr(cfg, f) for f in TUNABLE_FIELDS}


def _objective_value(metrics: dict) -> float:
    """Same shape as black_sheep_reopt.py's own _objective_value - see this
    module's docstring's OBJECTIVE section for why recovery_factor (no
    second seismo axis here). trades==0 is a dead config (heavily
    penalized, not just ignored - a schedule that never trades trivially
    "wins" on drawdown and must never look attractive to the sampler)."""
    if metrics.get("trades", 0) == 0:
        return -1000.0
    rf = metrics.get("recovery_factor")
    if rf is not None:
        return rf
    net_profit = metrics.get("net_profit", 0.0)
    return 100.0 + net_profit if net_profit > 0 else -500.0


def _run_basket(configs: dict, date_from: datetime, date_to: datetime, deposit: float,
                stop_out_level_percent: float | None, ledger_sweep: bool,
                basket_kwargs: dict) -> dict:
    """One full-basket run_portfolio() call -> compute_metrics() dict, the
    same "basket joint profitability" shape multicur_report.py's own
    account_metrics and black_sheep_reopt.py's _run_basket already use. No
    joint_seismo_score() here - see module docstring's OBJECTIVE section."""
    legs = build_legs_from_configs(configs, date_from, date_to, **basket_kwargs)
    results = run_portfolio(legs, deposit=deposit,
                            stop_out_level_percent=stop_out_level_percent,
                            ledger_sweep=ledger_sweep)
    return compute_metrics(joint_cycles(results), reference_deposit=deposit)


def optimize_trading_blocks(
    configs: dict[str, "SupervisorConfig"],
    date_from: datetime,
    date_to: datetime,
    n_trials: int,
    block_fields: tuple[str, ...] = DEFAULT_BLOCK_FIELDS,
    apply_to: set[str] | None = None,
    deposit: float = 10000.0,
    stop_out_level_percent: float | None = None,
    ledger_sweep: bool = False,
    seed: int = 42,
    **basket_kwargs,
) -> dict:
    """Search for a no-trade SCHEDULE (`block_fields` values) that maximizes
    the WHOLE basket's joint recovery_factor, holding every other field of
    every leg's config completely fixed.

    apply_to: which legs receive the searched schedule (default: every leg
    in `configs`). Legs NOT in apply_to are passed to every trial's
    build_legs_from_configs() call completely unchanged - same "hold the
    rest constant" discipline black_sheep_reopt.py already established for
    its one black-sheep leg, generalized to a caller-chosen set here. Every
    leg named in apply_to ends up with the SAME `block_fields` values in a
    given trial - see module docstring's SHARED SCHEDULE section for why
    and how (a real Optuna mechanic, not hand-rolled plumbing).

    block_fields: must be a subset of ALLOWED_BLOCK_FIELDS (the weekly
    trade-window fields + the 10-slot intraday_first_order/intraday_stop_
    trade window families) - see module docstring for why this whitelist
    exists (bounds must be symbol-independent for every leg to safely share
    one sampled value).

    basket_kwargs: forwarded to build_legs_from_configs() for every run
    (leverage/grace_period_days/lookback_bars/enable_costs/require_cache -
    see that function's docstring). collect_float_curve is left at its
    default (False) - see module docstring's OBJECTIVE section.

    Returns {"apply_to": sorted list of symbols the schedule was applied
    to, "block_fields", "n_trials", "n_completed", "n_pruned",
    "baseline": {"windows" (dict[symbol, dict[field, value]] - each applied
    leg's OWN current block_fields values, which may differ leg-to-leg
    BEFORE optimization even though the search always converges on one
    shared schedule), "leg_configs" (dict[symbol, TUNABLE_FIELDS-shaped
    dict] - full baseline configs of the applied legs), "joint_metrics"
    (recovery_factor/net_profit/trades), "objective"}, "best": same shape
    plus "trial_number"/"schedule" (dict[field, value] - ONE shared
    schedule, identical on every applied leg by construction)/"objective",
    or None if every trial was pruned, "improved": bool (best trial's
    objective > baseline's objective), "trials": [{"trial", "state",
    "objective"?, "schedule"?, "joint_metrics"?, "pruned_reason"?}, ...] in
    trial order (leg_configs omitted per-trial to keep the history compact -
    same discipline black_sheep_reopt.py's own trial history already
    uses)}."""
    if not configs:
        raise ValueError("optimize_trading_blocks needs at least one (symbol, SupervisorConfig)")
    if n_trials < 1:
        raise ValueError(f"n_trials must be >= 1, got {n_trials}")
    if not block_fields:
        raise ValueError("block_fields must name at least one field to search over")

    unknown_block_fields = set(block_fields) - ALLOWED_BLOCK_FIELDS
    if unknown_block_fields:
        raise ValueError(
            f"block_fields contains field(s) outside ALLOWED_BLOCK_FIELDS: "
            f"{sorted(unknown_block_fields)} - this module shares ONE sampled value across "
            f"every leg in apply_to (module docstring's SHARED SCHEDULE note), which is only "
            f"safe for fields whose bounds do not depend on symbol (the weekly/intraday window "
            f"fields); a symbol-dependent field would silently sample the wrong bounds for every "
            f"leg after the first instead of raising")

    apply_symbols = set(apply_to) if apply_to is not None else set(configs)
    unknown_apply = apply_symbols - set(configs)
    if unknown_apply:
        raise ValueError(f"apply_to contains symbol(s) not in configs: {sorted(unknown_apply)}")
    if not apply_symbols:
        raise ValueError("apply_to must name at least one symbol")
    # sorted: deterministic per-trial call order for suggest_config() below -
    # the shared-value Optuna caching trick only needs SOME fixed order to be
    # reproducible across runs with the same seed, not any particular one.
    apply_symbols_sorted = sorted(apply_symbols)

    basket_kwargs = dict(basket_kwargs)

    baseline_metrics = _run_basket(
        configs, date_from, date_to, deposit, stop_out_level_percent, ledger_sweep, basket_kwargs)
    baseline_objective = _objective_value(baseline_metrics)
    baseline_summary = {
        "windows": {
            symbol: {field: getattr(configs[symbol], field) for field in block_fields}
            for symbol in apply_symbols_sorted
        },
        # full TUNABLE_FIELDS-shaped configs of the applied legs - lets a
        # caller actually deploy the baseline/best schedule (not just read
        # the window fields in isolation), same "full dict, not just the
        # active subset" shape as black_sheep_reopt.py's black_sheep_config.
        "leg_configs": {symbol: _config_dict(configs[symbol]) for symbol in apply_symbols_sorted},
        "joint_metrics": {
            "recovery_factor": baseline_metrics.get("recovery_factor"),
            "net_profit": baseline_metrics.get("net_profit"),
            "trades": baseline_metrics.get("trades", 0),
        },
        "objective": baseline_objective,
    }

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))

    def _objective(trial: optuna.Trial) -> float:
        trial_configs = dict(configs)
        problems_by_symbol = []
        for symbol in apply_symbols_sorted:
            base = configs[symbol]
            cfg = suggest_config(trial, symbol, base.timeframe, base.use_probe,
                                 active_fields=block_fields, baseline=base)
            problems = cfg.validate()
            if problems:
                problems_by_symbol.append(f"{symbol}: " + "; ".join(problems))
            trial_configs[symbol] = cfg
        if problems_by_symbol:
            trial.set_user_attr("pruned_reason", " | ".join(problems_by_symbol))
            raise optuna.TrialPruned()

        # every applied leg carries the SAME block_fields values by
        # construction (module docstring's SHARED SCHEDULE section) -
        # report the schedule once, read off the first applied leg.
        first_cfg = trial_configs[apply_symbols_sorted[0]]
        schedule = {field: getattr(first_cfg, field) for field in block_fields}

        metrics = _run_basket(
            trial_configs, date_from, date_to, deposit, stop_out_level_percent, ledger_sweep, basket_kwargs)
        objective_value = _objective_value(metrics)

        trial.set_user_attr("schedule", schedule)
        trial.set_user_attr(
            "leg_configs", {symbol: _config_dict(trial_configs[symbol]) for symbol in apply_symbols_sorted})
        trial.set_user_attr("joint_metrics", {
            "recovery_factor": metrics.get("recovery_factor"),
            "net_profit": metrics.get("net_profit"),
            "trades": metrics.get("trades", 0),
        })
        return objective_value

    study.optimize(_objective, n_trials=n_trials)

    trials_out = []
    for t in study.trials:
        entry = {"trial": t.number, "state": t.state.name}
        if t.state == optuna.trial.TrialState.PRUNED:
            entry["pruned_reason"] = t.user_attrs.get("pruned_reason")
        elif t.state == optuna.trial.TrialState.COMPLETE:
            entry["objective"] = t.value
            entry["schedule"] = t.user_attrs.get("schedule")
            entry["joint_metrics"] = t.user_attrs.get("joint_metrics")
        trials_out.append(entry)

    completed = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    best = None
    improved = False
    if completed:
        best_trial = study.best_trial
        best = {
            "trial_number": best_trial.number,
            "schedule": best_trial.user_attrs["schedule"],
            "leg_configs": best_trial.user_attrs["leg_configs"],
            "joint_metrics": best_trial.user_attrs["joint_metrics"],
            "objective": best_trial.value,
        }
        improved = best["objective"] > baseline_objective

    return {
        "apply_to": apply_symbols_sorted,
        "block_fields": block_fields,
        "n_trials": n_trials,
        "n_completed": len(completed),
        "n_pruned": len(study.trials) - len(completed),
        "baseline": baseline_summary,
        "best": best,
        "improved": improved,
        "trials": trials_out,
    }
