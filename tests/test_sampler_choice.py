# -*- coding: utf-8 -*-
"""2026-07-12 (I1 meta-optimization design): make_sampler() is the small,
scoped infrastructure hook OPTIMIZER_SCALING_DESIGN.md's ranked comparison
recommends building WITHOUT running a real sampler-comparison campaign - a
one-flag (--sampler) way to swap optuna's sampler later, once staged search
(python_bridge/staged_search.py, the #1-ranked angle) has actually reduced
per-stage dimensionality enough that a real head-to-head becomes worth the
compute. These tests only check the wrapper wires to genuine optuna sampler
classes correctly - no claim any non-default choice is better here."""
import optuna
import pytest

from python_bridge.optimize_supervisor_config_fast import make_sampler


def test_make_sampler_default_tpe_is_unchanged_behavior():
    sampler = make_sampler("tpe", seed=42)
    assert isinstance(sampler, optuna.samplers.TPESampler)


@pytest.mark.parametrize("name, cls", [
    ("nsga2", optuna.samplers.NSGAIISampler),
    ("cmaes", optuna.samplers.CmaEsSampler),
    ("qmc", optuna.samplers.QMCSampler),
])
def test_make_sampler_resolves_every_advertised_choice(name, cls):
    assert isinstance(make_sampler(name, seed=1), cls)


def test_make_sampler_same_seed_tpe_is_reproducible():
    """Same seed -> same sampler decisions - the resume-safety property
    optimize()'s docstring warns about (a changed sampler_name mid-campaign
    silently changes strategy on resume, since optuna doesn't persist the
    sampler object itself in the journal)."""
    def objective(trial):
        return trial.suggest_float("x", 0.0, 1.0)

    results = []
    for _ in range(2):
        study = optuna.create_study(sampler=make_sampler("tpe", seed=7))
        study.optimize(objective, n_trials=5)
        results.append([t.params["x"] for t in study.trials])
    assert results[0] == results[1]


def test_make_sampler_rejects_unknown_name():
    with pytest.raises(ValueError, match="unknown sampler"):
        make_sampler("not_a_real_sampler", seed=1)
