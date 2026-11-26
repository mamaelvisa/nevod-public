# -*- coding: utf-8 -*-
"""B4 (ROADMAP.md, 2026-07-11/12): targeted re-optimization of a basket's
"black sheep" leg - once A3's basket_leave_one_out() (basket_seismo.py)
flags a leg as harmful to the joint curve, RESCUE it instead of just
removing it. Runs a real Optuna search campaign that samples ONLY the
black-sheep symbol's own SupervisorConfig fields (search_space.py's
suggest_config()/DEFAULT_ACTIVE_FIELDS, unchanged - the same per-field
bounds/sampling machinery the single-symbol optimizers use, just pointed at
one leg), holding every OTHER leg's config byte-identical across every
trial, and scores each candidate by re-running the WHOLE basket through
basket_builder.py::build_legs_from_configs() + engine.portfolio.
run_portfolio() (B1) - never the black-sheep leg in isolation, since the
whole point is whether the GROUP's joint curve actually gets safer, not
whether the leg looks better on its own chart.

A genuinely new optimization MODE, not analysis: each trial is a real,
expensive full-basket run_portfolio() call, driven in-process by a plain
optuna.Study.optimize() loop (no subprocess dispatch, unlike optimize_
supervisor_config_fast.py's AdaptiveScheduler/wave architecture) - this is
a small, TARGETED search over one leg's parameters (n_trials in the tens,
not a mass campaign over the ~180-field catalog), so the per-trial cost of
building K engines and stepping through K tick tapes is the point, not a
problem to route around.

OBJECTIVE (judgment call, 2026-07-12 - flag for review): this module
optimizes the joint BALANCE-based recovery_factor (report.py::
compute_metrics()'s net_profit / max balance drawdown, computed over
basket_seismo.joint_cycles()'s pooled closed-cycle list) as Optuna's
PRIMARY objective, and treats joint_seismo_score() (the same 0-100 danger
score basket_leave_one_out() ranks removals by) as a SEPARATE, REPORTED
acceptance bar - not folded into one blended number. Two reasons:
1. compute_metrics(joint_cycles(results), reference_deposit=deposit)
   WITHOUT a floating curve is already this project's established "basket
   joint profitability" figure - scripts/multicur_report.py's own
   account_metrics computes it exactly this way (`compute_metrics(all_
   cycles, reference_deposit=DEPOSIT)`, no floating_pnl_curve passed).
   There is no joint, basket-wide PER-TICK equity curve machinery
   anywhere in this codebase yet (joint_hourly_curves() is hourly and
   safety-biased - built for seismo screening, not a real mark-to-market
   series); building one just for this objective would be scope creep
   for a first version of a targeted search, not a natural reuse.
2. Folding seismo_score into the objective (e.g. recovery_factor - lambda
   * seismo_score) requires picking a lambda with no principled scale to
   anchor it to. Reporting seismo_score PER TRIAL and computing an
   explicit "rescued" verdict from both axes together (see below) is more
   transparent than a hidden blend, and matches this project's existing
   report-then-decide style (basket_leave_one_out's own "black_sheep"
   field is a similar plain threshold, not a fitted score).
This does mean a pure profitability search COULD find a config that
improves recovery_factor while making the seismo score worse (chasing
profit through more floating exposure) - that is exactly why "rescued"
below requires BOTH axes to have strictly IMPROVED versus the original
basket, not just the optimized one - a one-axis win is reported (via
profitability_improved/seismo_improved) but not called a rescue.

ACCOUNTGUARDS FIELDS ARE SAMPLED HERE (2026-07-12, judgment call - flag for
review): search_space.py's bounds machinery already knows guard_* fields
(AUTHOR_RANGES-backed, config.TUNABLE_FIELDS includes all 11). optimize_
supervisor_config_fast.py permanently REFUSES active_fields containing a
guard_* field, but for a documented, STRUCTURAL reason specific to that
path: its own trial engine (loadtest/supervisor_worker.py) never calls
run_interleaved, the only path that computes the combined cross-side
floating P&L AccountGuards needs, so a guard trip there would silently
never fire (see that module's optimize() docstring). That reasoning does
NOT apply here: engine/portfolio.py::run_portfolio() DOES put every leg's
both sides on one shared account and DOES evaluate AccountGuards for real
per visited tick (see run_portfolio()'s own `_guard_block`/`guard_state`/
`_LegGuardState` - close_all/stop_trade/bite are all live), and basket_
builder.py::build_legs_from_configs() ALWAYS wires `cfg.account_guards()`
into every leg regardless of caller kwargs (its own docstring: "account_
guards: ALWAYS wired in ... run_portfolio() genuinely puts both sides of a
leg on one shared account, so there is no reason to leave this basket-level
protection disabled"). A guard_* field sampled on the black-sheep leg here
is therefore evaluated exactly as it would be in a real run - no divergence
risk. Confirmed by reading engine/portfolio.py's guard block directly, not
assumed from the fast optimizer's precedent.

Uses collect_float_curve=True on EVERY trial's legs (forced, like basket_
builder.py::leg_factory_from_configs already forces it for basket_seismo
consumers) - joint_seismo_score() needs the dense per-tick floating curve
to build joint_hourly_curves() from; there is nothing to read otherwise.
basket_seismo.py's own docstring already flags this cost as acceptable for
"a deliberate analysis over a handful of legs, not a mass campaign's
workers" - this module's whole design (small n_trials, one leg varying)
stays inside that budget.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import optuna

from .basket_builder import build_legs_from_configs
from .basket_seismo import joint_cycles, joint_seismo_score
from .config import TUNABLE_FIELDS
from .engine.portfolio import run_portfolio
from .report import compute_metrics
from .search_space import DEFAULT_ACTIVE_FIELDS, suggest_config

if TYPE_CHECKING:
    from .config import SupervisorConfig

optuna.logging.set_verbosity(optuna.logging.WARNING)


def _config_dict(cfg: "SupervisorConfig") -> dict:
    """TUNABLE_FIELDS-shaped dict - the same shape RunCatalog stores as
    doc["config"] and optimize_supervisor_config_fast.py's own _config_dict
    produces (duplicated here, one line, to keep this module's imports free
    of that campaign driver's subprocess/scheduler machinery)."""
    return {f: getattr(cfg, f) for f in TUNABLE_FIELDS}


def _objective_value(metrics: dict) -> float:
    """Joint balance-based recovery_factor is the objective - see module
    docstring's OBJECTIVE section for why this, not equity_recovery_factor.
    trades==0 is a dead config (heavily penalized, not just ignored - a
    black-sheep candidate that simply stops trading trivially "fixes" the
    basket and must never look attractive to the sampler). recovery_factor
    is None exactly when balance_max_drawdown==0 (rare - e.g. a single
    winning cycle with zero drawdown); falls back to a net_profit-scaled
    figure, same shape as optimize_supervisor_config_fast.py's own
    _objective_value fallback."""
    if metrics.get("trades", 0) == 0:
        return -1000.0
    rf = metrics.get("recovery_factor")
    if rf is not None:
        return rf
    net_profit = metrics.get("net_profit", 0.0)
    return 100.0 + net_profit if net_profit > 0 else -500.0


def _run_basket(configs: dict, date_from: datetime, date_to: datetime, deposit: float,
                stop_out_level_percent: float | None, ledger_sweep: bool,
                basket_kwargs: dict) -> tuple[dict, dict]:
    """One full-basket run_portfolio() call -> (joint seismo score dict,
    joint compute_metrics() dict). Shared by the baseline run and every
    trial - the only difference between calls is what `configs` contains
    for the black-sheep symbol."""
    legs = build_legs_from_configs(configs, date_from, date_to, **basket_kwargs)
    results = run_portfolio(legs, deposit=deposit,
                            stop_out_level_percent=stop_out_level_percent,
                            ledger_sweep=ledger_sweep)
    score = joint_seismo_score(legs, results, deposit)
    metrics = compute_metrics(joint_cycles(results), reference_deposit=deposit)
    return score, metrics


def reoptimize_black_sheep(
    configs: dict[str, "SupervisorConfig"],
    black_sheep_symbol: str,
    date_from: datetime,
    date_to: datetime,
    n_trials: int,
    active_fields: tuple[str, ...] = DEFAULT_ACTIVE_FIELDS,
    baseline: "SupervisorConfig | None" = None,
    deposit: float = 10000.0,
    stop_out_level_percent: float | None = None,
    ledger_sweep: bool = False,
    seed: int = 42,
    **basket_kwargs,
) -> dict:
    """Re-optimize ONLY `configs[black_sheep_symbol]`'s fields in
    `active_fields`, holding every other symbol's config in `configs`
    completely fixed, scoring each candidate by the WHOLE basket's joint
    metrics (not the black-sheep leg alone).

    baseline: the SupervisorConfig suggest_config() copies non-active
    fields FROM and perturbs active fields AROUND (see search_space.py's
    own docstring). Defaults to `configs[black_sheep_symbol]` itself - the
    leg's OWN current config - so a "rescue" search explores around what
    is already deployed, not the EA's shipped defaults. timeframe/use_probe
    for sampling are taken from this same baseline config.

    basket_kwargs: forwarded to build_legs_from_configs() for every run
    (leverage/grace_period_days/lookback_bars/enable_costs/require_cache -
    see that function's docstring). collect_float_curve is force-set True
    regardless of what's passed - see module docstring.

    Returns {"black_sheep_symbol", "active_fields", "n_trials",
    "n_completed", "n_pruned", "baseline": {"black_sheep_config" (dict,
    TUNABLE_FIELDS-shaped), "joint_metrics" (recovery_factor/net_profit/
    trades), "joint_seismo_score"}, "best": same shape as baseline plus
    "trial_number"/"objective", or None if every trial was pruned,
    "profitability_improved": bool (best trial's objective > baseline's),
    "seismo_improved": bool (best trial's joint seismo_score < baseline's),
    "rescued": bool (BOTH of the above - a genuine two-axis improvement,
    not just a win on whichever axis was optimized), "trials":
    [{"trial", "state", "objective"?, "joint_metrics"?, "joint_seismo_
    score"?, "pruned_reason"?}, ...] in trial order, for judging
    convergence (at minimum the objective trace)}."""
    if black_sheep_symbol not in configs:
        raise ValueError(
            f"black_sheep_symbol {black_sheep_symbol!r} not in configs "
            f"(have {sorted(configs)}) - nothing to re-optimize")
    if len(configs) < 2:
        raise ValueError(
            "reoptimize_black_sheep needs at least 2 legs - nothing to hold "
            "fixed while the black-sheep leg is re-optimized against the group")
    if n_trials < 1:
        raise ValueError(f"n_trials must be >= 1, got {n_trials}")

    black_sheep_current = configs[black_sheep_symbol]
    sample_baseline = baseline if baseline is not None else black_sheep_current
    timeframe = sample_baseline.timeframe
    use_probe = sample_baseline.use_probe

    basket_kwargs = dict(basket_kwargs)
    # joint_seismo_score() needs the dense per-tick curve every trial - see
    # module docstring's "collect_float_curve" note.
    basket_kwargs["collect_float_curve"] = True

    baseline_score, baseline_metrics = _run_basket(
        configs, date_from, date_to, deposit, stop_out_level_percent, ledger_sweep, basket_kwargs)
    baseline_objective = _objective_value(baseline_metrics)
    baseline_summary = {
        "black_sheep_config": _config_dict(black_sheep_current),
        "joint_metrics": {
            "recovery_factor": baseline_metrics.get("recovery_factor"),
            "net_profit": baseline_metrics.get("net_profit"),
            "trades": baseline_metrics.get("trades", 0),
        },
        "objective": baseline_objective,
        "joint_seismo_score": baseline_score["seismo_score"],
    }

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))

    def _objective(trial: optuna.Trial) -> float:
        cfg = suggest_config(trial, black_sheep_symbol, timeframe, use_probe,
                             active_fields=active_fields, baseline=sample_baseline)
        problems = cfg.validate()
        if problems:
            trial.set_user_attr("pruned_reason", "; ".join(problems))
            raise optuna.TrialPruned()

        trial_configs = dict(configs)
        trial_configs[black_sheep_symbol] = cfg
        score, metrics = _run_basket(
            trial_configs, date_from, date_to, deposit, stop_out_level_percent, ledger_sweep, basket_kwargs)
        objective_value = _objective_value(metrics)

        trial.set_user_attr("black_sheep_config", _config_dict(cfg))
        trial.set_user_attr("joint_metrics", {
            "recovery_factor": metrics.get("recovery_factor"),
            "net_profit": metrics.get("net_profit"),
            "trades": metrics.get("trades", 0),
        })
        trial.set_user_attr("joint_seismo_score", score["seismo_score"])
        return objective_value

    study.optimize(_objective, n_trials=n_trials)

    trials_out = []
    for t in study.trials:
        entry = {"trial": t.number, "state": t.state.name}
        if t.state == optuna.trial.TrialState.PRUNED:
            entry["pruned_reason"] = t.user_attrs.get("pruned_reason")
        elif t.state == optuna.trial.TrialState.COMPLETE:
            entry["objective"] = t.value
            entry["joint_metrics"] = t.user_attrs.get("joint_metrics")
            entry["joint_seismo_score"] = t.user_attrs.get("joint_seismo_score")
        trials_out.append(entry)

    completed = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    best = None
    profitability_improved = False
    seismo_improved = False
    if completed:
        best_trial = study.best_trial
        best = {
            "trial_number": best_trial.number,
            "black_sheep_config": best_trial.user_attrs["black_sheep_config"],
            "joint_metrics": best_trial.user_attrs["joint_metrics"],
            "objective": best_trial.value,
            "joint_seismo_score": best_trial.user_attrs["joint_seismo_score"],
        }
        profitability_improved = best["objective"] > baseline_objective
        seismo_improved = best["joint_seismo_score"] < baseline_score["seismo_score"]

    return {
        "black_sheep_symbol": black_sheep_symbol,
        "active_fields": active_fields,
        "n_trials": n_trials,
        "n_completed": len(completed),
        "n_pruned": len(study.trials) - len(completed),
        "baseline": baseline_summary,
        "best": best,
        "profitability_improved": profitability_improved,
        "seismo_improved": seismo_improved,
        # a real "rescue": profit didn't get worse AND the basket got no
        # more dangerous - not just whichever single axis the sampler chased
        "rescued": profitability_improved and seismo_improved,
        "trials": trials_out,
    }
