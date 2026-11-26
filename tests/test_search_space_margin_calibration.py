# -*- coding: utf-8 -*-
"""Regression guard for the 2026-07-15 fix (STATE.md's "DEFAULT_ACTIVE_FIELDS
margin-prunes ~100%" finding): AUTHOR_RANGES["MaxLotCoef"]/["MinLot"]
(config.py) were empirically recalibrated so a bare campaign (no --tune,
sampling DEFAULT_ACTIVE_FIELDS) actually produces a usable fraction of
margin-safe trials instead of getting pruned almost every time. This test
locks in a MINIMUM pass rate so a future AUTHOR_RANGES edit (or a
margin_check.py change) that silently reintroduces near-total pruning
fails loudly here instead of only being noticed after a real campaign
burns its whole trial budget on nothing.
"""
import optuna

from python_bridge import margin_check, symbol_spec
from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS, suggest_config

# Empirically calibrated 2026-07-15 (500-trial TPE sweep at EURUSD/$10k/
# 1:500): the tightened ranges land around 31%. A wide floor (15%) avoids
# a flaky test on sampler-seed noise while still catching a real regression
# back toward the old ~0-1% pruning behavior.
_MIN_PASS_RATE = 0.15
_N_TRIALS = 300


def test_default_active_fields_survive_margin_check_at_a_useful_rate():
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    spec = symbol_spec.load("EURUSD")
    study = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=7))

    passed = 0
    for _ in range(_N_TRIALS):
        trial = study.ask()
        cfg = suggest_config(trial, "EURUSD", "M1", False, DEFAULT_ACTIVE_FIELDS)
        results = margin_check.check_both_sides(
            cfg, deposit=10000.0, leverage=500, price=1.10,
            pip_size=spec.pip_size, contract_size=spec.usd_per_unit_per_lot,
        )
        ok = all(r.safe for r in results.values())
        if ok:
            passed += 1
        study.tell(trial, 1.0 if ok else 0.0)

    rate = passed / _N_TRIALS
    assert rate >= _MIN_PASS_RATE, (
        f"only {rate:.1%} of DEFAULT_ACTIVE_FIELDS trials survived margin_check "
        f"(want >= {_MIN_PASS_RATE:.0%}) - AUTHOR_RANGES['MaxLotCoef']/['MinLot'] "
        f"(config.py) may need re-calibration, or margin_check.py's safety "
        f"fraction/logic changed - see this test's module docstring"
    )
