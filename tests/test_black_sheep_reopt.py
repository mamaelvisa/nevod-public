# -*- coding: utf-8 -*-
"""B4 (ROADMAP.md): python_bridge/black_sheep_reopt.py::reoptimize_black_sheep()
on a small synthetic 2-leg basket (EURUSD as the black sheep, TESTGBP held
fixed) - same monkeypatched-I/O technique as tests/test_basket_builder.py
(no real tick_cache/MT5/symbol_spec.json anywhere in this module), a real
Optuna search over a couple of trials, not a real-data campaign.

What this proves, per ROADMAP.md's B4 test requirements:
1. ONLY the black-sheep leg's config actually varies across trials - the
   OTHER leg's SupervisorConfig is byte-identical on every single
   build_legs_from_configs() call (baseline call AND every trial), verified
   by spying on that exact call, not just trusting the wiring by inspection
   - a real regression risk if the "hold everything else fixed" plumbing
   were wrong (e.g. accidentally re-sampling every leg, or leaking a stale
   trial's config into the next one).
2. reoptimize_black_sheep() returns a real best-trial result (a completed
   trial, a config, objective/metrics/seismo_score all present).
3. The before/after joint-metric comparison is present and NUMERICALLY
   correct - baseline is cross-checked against a direct, independent
   build_legs_from_configs()+run_portfolio()+joint_seismo_score()+
   compute_metrics() call on the unmodified basket (same cross-check
   discipline as test_basket_seismo.py's own "must not silently transform
   scores" test).
"""

import dataclasses
from datetime import datetime

import pandas as pd
import pytest

import python_bridge.black_sheep_reopt as bsr
import python_bridge.precompute_backtest_overrides as pbo
import python_bridge.symbol_spec as symbol_spec
import python_bridge.tick_cache as tick_cache
from python_bridge.basket_builder import build_legs_from_configs
from python_bridge.basket_seismo import joint_cycles, joint_seismo_score
from python_bridge.config import TUNABLE_FIELDS, SupervisorConfig
from python_bridge.engine.portfolio import run_portfolio
from python_bridge.report import compute_metrics
from python_bridge.symbol_spec import SymbolSpec

CONTRACT = 100_000.0
DEPOSIT = 10_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")  # Wednesday - inside the default trade window

# --------------------------------------------------------------------------
# fixtures - same shape as test_basket_builder.py's own synthetic basket
# (EURUSD: USD profit, no conversion; TESTGBP: GBP profit, direct-quoted
# via GBPUSD) - reused rather than reinvented, known-good numbers.
# --------------------------------------------------------------------------

_FIXED_ROW = {
    "time": int(datetime(2024, 1, 1).timestamp()),
    "long": {"open_positions": True, "open_first_order": True, "grid_step": 500,
             "take_proffit": 20, "multi_lots_factor": 1.4, "mult_stop": 0, "max_lot": 0.0},
    "short": {"open_positions": True, "open_first_order": True, "grid_step": 500,
              "take_proffit": 20, "multi_lots_factor": 1.4, "mult_stop": 0, "max_lot": 0.0},
}

_EURUSD_ROWS = [(0, 1.1000, 1.10002), (30, 1.1000, 1.10002),
               (60, 1.1025, 1.10252), (90, 1.1025, 1.10252)]
_TESTGBP_ROWS = [(0, 0.8500, 0.85002), (30, 0.8500, 0.85002),
                 (60, 0.8525, 0.85252), (90, 0.8525, 0.85252)]
_GBPUSD_ROWS = [(-10, 1.2500, 1.25002), (40, 1.3000, 1.30002)]


def _ticks(rows, t0=T0):
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=s), bid, ask) for s, bid, ask in rows],
        columns=["time", "bid", "ask"],
    )


_TAPES = {
    "EURUSD": _ticks(_EURUSD_ROWS),
    "TESTGBP": _ticks(_TESTGBP_ROWS),
    "GBPUSD": _ticks(_GBPUSD_ROWS),
}
_PIP_SIZES = {"EURUSD": 0.0001, "TESTGBP": 0.0001}
_SPECS = {
    "EURUSD": SymbolSpec(**symbol_spec._EURUSD_FALLBACK),
    "TESTGBP": SymbolSpec(
        symbol="TESTGBP", digits=5, point=0.00001, contract_size=CONTRACT,
        volume_min=0.01, volume_step=0.01, volume_max=500.0, stops_level=0, freeze_level=0,
        swap_mode=1, swap_long=-1.0, swap_short=1.0, swap_rollover3days=3,
        tick_value=1.0, tick_size=0.00001, currency_base="EUR", currency_profit="GBP",
        currency_margin="EUR", margin_hedged=0.0,
        # T82: a synthetic symbol has no broker to probe - it must STATE its
        # schedule. FX windows, not always-open: these fixtures pin behaviour
        # measured under the BrokerR FX sessions.
        sessions=symbol_spec.SESSIONS_ROBOFOREX_FX,
    ),
}


def _patch_io(monkeypatch):
    monkeypatch.setattr(tick_cache, "load_or_fetch_mmap",
                        lambda sym, *a, **k: _TAPES[sym])
    monkeypatch.setattr(tick_cache, "load_or_fetch_rates",
                        lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(tick_cache, "load_pip_size",
                        lambda sym, *a, **k: _PIP_SIZES.get(sym, 0.0001))
    monkeypatch.setattr(symbol_spec, "load", lambda sym, *a, **k: _SPECS[sym])
    monkeypatch.setattr(pbo, "build_schedule_rows", lambda cfg, df, pip_size: [_FIXED_ROW])


def _configs() -> dict[str, SupervisorConfig]:
    # vol_candle_max_size=0: disables the oversized-candle pause gate (same
    # reasoning as test_basket_builder.py's own _configs()).
    return {
        "EURUSD": SupervisorConfig(symbol="EURUSD", vol_candle_max_size=0),
        "TESTGBP": SupervisorConfig(symbol="TESTGBP", vol_candle_max_size=0),
    }


_BASKET_KWARGS = dict(grace_period_days=0, leverage=500)
_ACTIVE_FIELDS = ("lots_base_buy", "lots_base_sell")


def _spy_build_legs_from_configs(monkeypatch, calls: list):
    """Wraps the REAL build_legs_from_configs (still does the actual work,
    including the monkeypatched I/O above) with a spy that snapshots every
    symbol's full SupervisorConfig (as a plain dict) on every call - the
    only reliable way to prove "every other leg's config never changes
    across trials" instead of just trusting the wiring."""
    def _spy(configs, *args, **kwargs):
        calls.append({sym: dataclasses.asdict(cfg) for sym, cfg in configs.items()})
        return build_legs_from_configs(configs, *args, **kwargs)

    monkeypatch.setattr(bsr, "build_legs_from_configs", _spy)


# --------------------------------------------------------------------------
# validation guards
# --------------------------------------------------------------------------

def test_unknown_black_sheep_symbol_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="not in configs"):
        bsr.reoptimize_black_sheep(_configs(), "NOPE", datetime(2025, 1, 1), datetime(2025, 1, 2), 2)


def test_single_leg_basket_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="at least 2 legs"):
        bsr.reoptimize_black_sheep({"EURUSD": SupervisorConfig(symbol="EURUSD")}, "EURUSD",
                                   datetime(2025, 1, 1), datetime(2025, 1, 2), 2)


def test_zero_trials_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="n_trials must be"):
        bsr.reoptimize_black_sheep(_configs(), "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), 0)


# --------------------------------------------------------------------------
# the real thing
# --------------------------------------------------------------------------

def test_reoptimize_black_sheep_end_to_end(monkeypatch):
    _patch_io(monkeypatch)
    calls: list = []
    _spy_build_legs_from_configs(monkeypatch, calls)

    configs = _configs()
    n_trials = 5
    out = bsr.reoptimize_black_sheep(
        configs, "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), n_trials,
        active_fields=_ACTIVE_FIELDS, deposit=DEPOSIT, seed=7, **_BASKET_KWARGS,
    )

    # --- top-level shape ---
    assert out["black_sheep_symbol"] == "EURUSD"
    assert out["active_fields"] == _ACTIVE_FIELDS
    assert out["n_trials"] == n_trials
    assert out["n_completed"] + out["n_pruned"] == n_trials
    assert len(out["trials"]) == n_trials

    # --- (1) only the black-sheep leg's config varies; TESTGBP is
    # byte-identical on EVERY build_legs_from_configs() call, baseline
    # included (n_trials completed trials + 1 baseline call, at least) ---
    assert len(calls) >= n_trials  # baseline + every non-pruned trial
    original_testgbp = dataclasses.asdict(configs["TESTGBP"])
    for call in calls:
        assert call["TESTGBP"] == original_testgbp

    eurusd_lots_seen = {call["EURUSD"]["lots_base_buy"] for call in calls}
    # real sampling happened - not every trial got the same value (TPE over
    # a continuous (0.01, 30) range with 5 trials - collision is
    # astronomically unlikely)
    assert len(eurusd_lots_seen) > 1

    # a non-active field on the black-sheep leg itself also never drifts
    # away from the baseline (suggest_config only touches active_fields)
    for call in calls:
        assert call["EURUSD"]["symbol"] == "EURUSD"
        assert call["EURUSD"]["timeframe"] == configs["EURUSD"].timeframe

    # --- (2) a real best-trial result ---
    assert out["n_completed"] >= 1  # lots_base has no validate() coupling - nothing should prune here
    best = out["best"]
    assert best is not None
    assert isinstance(best["trial_number"], int)
    assert set(TUNABLE_FIELDS) >= set(best["black_sheep_config"].keys())
    assert "lots_base_buy" in best["black_sheep_config"]
    assert isinstance(best["objective"], float)
    assert isinstance(best["joint_seismo_score"], float)
    assert "recovery_factor" in best["joint_metrics"]

    # the winning trial really is the argmax over completed trials'
    # objectives - not just "some" trial
    completed_objectives = [t["objective"] for t in out["trials"] if t["state"] == "COMPLETE"]
    assert best["objective"] == max(completed_objectives)

    # --- (3) before/after joint-metric comparison, cross-checked against
    # an INDEPENDENT direct call on the unmodified basket (same discipline
    # as test_basket_seismo.py's own "must not silently transform scores") ---
    direct_legs = build_legs_from_configs(configs, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                          collect_float_curve=True, **_BASKET_KWARGS)
    direct_results = run_portfolio(direct_legs, deposit=DEPOSIT)
    direct_score = joint_seismo_score(direct_legs, direct_results, DEPOSIT)
    direct_metrics = compute_metrics(joint_cycles(direct_results), reference_deposit=DEPOSIT)

    assert out["baseline"]["joint_seismo_score"] == direct_score["seismo_score"]
    assert out["baseline"]["joint_metrics"]["recovery_factor"] == direct_metrics.get("recovery_factor")
    assert out["baseline"]["joint_metrics"]["net_profit"] == direct_metrics.get("net_profit")
    assert out["baseline"]["joint_metrics"]["trades"] == direct_metrics.get("trades", 0)
    assert out["baseline"]["black_sheep_config"] == {f: getattr(configs["EURUSD"], f) for f in TUNABLE_FIELDS}

    # the improvement flags are exactly what they claim to be (internal
    # consistency, direct from the returned numbers - a regression guard on
    # the objective/seismo comparison logic itself)
    assert out["profitability_improved"] == (best["objective"] > out["baseline"]["objective"])
    assert out["seismo_improved"] == (
        best["joint_seismo_score"] < out["baseline"]["joint_seismo_score"])
    assert out["rescued"] == (out["profitability_improved"] and out["seismo_improved"])


def test_baseline_uses_black_sheeps_own_current_config_by_default(monkeypatch):
    """suggest_config's `baseline` (what non-active fields are copied FROM,
    and what active fields are perturbed AROUND) defaults to configs[black_
    sheep_symbol] itself - a rescue search explores around the leg's OWN
    deployed config, not the EA's shipped defaults. Checked via a non-active
    field: max_open_orders_base_buy, set to a non-default value on the
    black sheep's current config, must survive into every trial's config
    unchanged (it's not in _ACTIVE_FIELDS, so it's a pure baseline copy)."""
    _patch_io(monkeypatch)
    calls: list = []
    _spy_build_legs_from_configs(monkeypatch, calls)

    configs = _configs()
    configs["EURUSD"] = dataclasses.replace(configs["EURUSD"], max_open_orders_base_buy=3)

    bsr.reoptimize_black_sheep(
        configs, "EURUSD", datetime(2025, 1, 1), datetime(2025, 1, 2), 3,
        active_fields=_ACTIVE_FIELDS, deposit=DEPOSIT, seed=3, **_BASKET_KWARGS,
    )

    for call in calls:
        assert call["EURUSD"]["max_open_orders_base_buy"] == 3
