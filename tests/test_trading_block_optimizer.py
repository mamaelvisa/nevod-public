# -*- coding: utf-8 -*-
"""F1 (ROADMAP.md): python_bridge/trading_block_optimizer.py::
optimize_trading_blocks() on a small synthetic 2-leg basket (EURUSD +
TESTGBP), same monkeypatched-I/O technique as tests/test_black_sheep_
reopt.py (no real tick_cache/MT5/symbol_spec.json anywhere in this module),
a real Optuna search over a couple of trials, not a real-data campaign.

What this proves, per the F1 task's own test requirements:
1. ONLY block_fields actually vary across trials, for legs in apply_to -
   every OTHER field (including every other TUNABLE_FIELDS field) is
   byte-identical to that leg's own baseline on every single
   build_legs_from_configs() call (baseline call AND every trial), verified
   by spying on that exact call - same technique as test_black_sheep_
   reopt.py's own "only the black-sheep leg varies" proof.
2. Legs NOT in apply_to are completely unchanged (including their OWN
   block-window fields) on every call - apply_to actually scopes the
   search, it doesn't just relabel which fields get reported.
3. The SHARED SCHEDULE mechanic (module docstring) actually produces
   IDENTICAL block_fields values across every applied leg within one
   trial - not just asserted by reading the Optuna docs, checked directly
   against the spied configs, plus a small isolated regression test of the
   underlying Optuna idempotent-suggest mechanic itself (this module's
   design depends on it staying true across optuna upgrades).
4. optimize_trading_blocks() returns a real best-trial result and a
   before/after comparison cross-checked against an INDEPENDENT direct
   build_legs_from_configs()+run_portfolio()+compute_metrics() call on the
   unmodified basket (same discipline as test_black_sheep_reopt.py's own
   baseline cross-check).
"""

import dataclasses
from datetime import datetime

import optuna
import pandas as pd
import pytest

import python_bridge.precompute_backtest_overrides as pbo
import python_bridge.symbol_spec as symbol_spec
import python_bridge.tick_cache as tick_cache
import python_bridge.trading_block_optimizer as tbo
from python_bridge.basket_builder import build_legs_from_configs
from python_bridge.basket_seismo import joint_cycles
from python_bridge.config import TUNABLE_FIELDS, SupervisorConfig
from python_bridge.engine.portfolio import run_portfolio
from python_bridge.report import compute_metrics
from python_bridge.symbol_spec import SymbolSpec

CONTRACT = 100_000.0
DEPOSIT = 10_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")  # Wednesday - inside the default trade window

# --------------------------------------------------------------------------
# fixtures - same shape as test_black_sheep_reopt.py's own synthetic basket
# (EURUSD: USD profit, no conversion; TESTGBP: GBP profit, direct-quoted via
# GBPUSD) - reused rather than reinvented, known-good numbers.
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


def _spy_build_legs_from_configs(monkeypatch, calls: list):
    """Wraps the REAL build_legs_from_configs (still does the actual work,
    including the monkeypatched I/O above) with a spy that snapshots every
    symbol's full SupervisorConfig (as a plain dict) on every call - the
    only reliable way to prove "everything but block_fields never changes"
    and "every applied leg shares one schedule" instead of just trusting
    the wiring (same technique as test_black_sheep_reopt.py's own spy)."""
    def _spy(configs, *args, **kwargs):
        calls.append({sym: dataclasses.asdict(cfg) for sym, cfg in configs.items()})
        return build_legs_from_configs(configs, *args, **kwargs)

    monkeypatch.setattr(tbo, "build_legs_from_configs", _spy)


# --------------------------------------------------------------------------
# validation guards
# --------------------------------------------------------------------------

def test_empty_configs_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="at least one"):
        tbo.optimize_trading_blocks({}, datetime(2025, 1, 1), datetime(2025, 1, 2), 2)


def test_zero_trials_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="n_trials must be"):
        tbo.optimize_trading_blocks(_configs(), datetime(2025, 1, 1), datetime(2025, 1, 2), 0)


def test_empty_block_fields_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="block_fields must name"):
        tbo.optimize_trading_blocks(_configs(), datetime(2025, 1, 1), datetime(2025, 1, 2), 2,
                                    block_fields=())


def test_unknown_block_field_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="outside ALLOWED_BLOCK_FIELDS"):
        tbo.optimize_trading_blocks(_configs(), datetime(2025, 1, 1), datetime(2025, 1, 2), 2,
                                    block_fields=("lots_base_buy",))


def test_unknown_apply_to_symbol_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="not in configs"):
        tbo.optimize_trading_blocks(_configs(), datetime(2025, 1, 1), datetime(2025, 1, 2), 2,
                                    apply_to={"NOPE"})


def test_empty_apply_to_raises(monkeypatch):
    _patch_io(monkeypatch)
    with pytest.raises(ValueError, match="apply_to must name"):
        tbo.optimize_trading_blocks(_configs(), datetime(2025, 1, 1), datetime(2025, 1, 2), 2,
                                    apply_to=set())


def test_default_block_fields_subset_of_allowed():
    assert set(tbo.DEFAULT_BLOCK_FIELDS) <= tbo.ALLOWED_BLOCK_FIELDS
    # weekly (6) + one intraday_stop_trade slot (4) = 10, see module
    # docstring's DEFAULT BLOCK-FIELDS SUBSET reasoning.
    assert len(tbo.DEFAULT_BLOCK_FIELDS) == 10
    assert set(tbo._WEEKLY_WINDOW_FIELDS) <= set(tbo.DEFAULT_BLOCK_FIELDS)
    assert all(f.startswith("intraday_stop_trade_window1_")
              for f in tbo.DEFAULT_BLOCK_FIELDS if f.startswith("intraday_"))
    # full catalog: 6 weekly + 2 families x 10 slots x 4 sub-fields = 86
    assert len(tbo.ALLOWED_BLOCK_FIELDS) == 86


# --------------------------------------------------------------------------
# the Optuna mechanic this whole module's SHARED SCHEDULE design depends on
# --------------------------------------------------------------------------

def test_optuna_suggest_is_idempotent_within_a_trial():
    """Regression guard for the exact mechanic module docstring's SHARED
    SCHEDULE section relies on: calling trial.suggest_int() twice with the
    SAME name and bounds within one trial returns the cached first value,
    it does not resample. If a future optuna upgrade ever changes this,
    optimize_trading_blocks() would silently start giving different legs
    DIFFERENT schedules in the same trial - this test would catch that."""
    seen = []

    def _obj(trial):
        a = trial.suggest_int("trade_start_day", 0, 6)
        b = trial.suggest_int("trade_start_day", 0, 6)
        seen.append((a, b))
        return 0.0

    study = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=1))
    study.optimize(_obj, n_trials=8)
    assert all(a == b for a, b in seen)


# --------------------------------------------------------------------------
# the real thing
# --------------------------------------------------------------------------

def test_optimize_trading_blocks_end_to_end(monkeypatch):
    _patch_io(monkeypatch)
    calls: list = []
    _spy_build_legs_from_configs(monkeypatch, calls)

    configs = _configs()
    n_trials = 5
    out = tbo.optimize_trading_blocks(
        configs, datetime(2025, 1, 1), datetime(2025, 1, 2), n_trials,
        deposit=DEPOSIT, seed=7, **_BASKET_KWARGS,
    )

    # --- top-level shape ---
    assert out["apply_to"] == ["EURUSD", "TESTGBP"]
    assert out["block_fields"] == tbo.DEFAULT_BLOCK_FIELDS
    assert out["n_trials"] == n_trials
    assert out["n_completed"] + out["n_pruned"] == n_trials
    assert len(out["trials"]) == n_trials

    # --- (1) only block_fields vary; every other field of every applied
    # leg's config is byte-identical to that leg's OWN baseline on every
    # single build_legs_from_configs() call, baseline included ---
    assert len(calls) >= 1  # at least the baseline call
    original = {sym: dataclasses.asdict(cfg) for sym, cfg in configs.items()}
    non_block_fields = [f.name for f in dataclasses.fields(SupervisorConfig)
                        if f.name not in tbo.DEFAULT_BLOCK_FIELDS]
    for call in calls:
        for sym in ("EURUSD", "TESTGBP"):
            for field in non_block_fields:
                assert call[sym][field] == original[sym][field], (
                    f"non-block field {field!r} drifted on leg {sym!r}")

    # real sampling happened on at least one block field across trials
    seen_start_days = {call["EURUSD"]["trade_start_day"] for call in calls}
    assert len(seen_start_days) > 1

    # --- (2) SHARED SCHEDULE: every applied leg carries IDENTICAL
    # block_fields values within a single call (basket-wide schedule, not
    # independently-sampled per leg) ---
    for call in calls:
        for field in tbo.DEFAULT_BLOCK_FIELDS:
            assert call["EURUSD"][field] == call["TESTGBP"][field], (
                f"block field {field!r} diverged between legs in one trial - "
                f"the shared-schedule mechanic (module docstring) is broken")

    # --- (3) a real best-trial result ---
    assert out["n_completed"] >= 1  # only the day-ordering constraint can prune here
    best = out["best"]
    assert best is not None
    assert isinstance(best["trial_number"], int)
    assert set(tbo.DEFAULT_BLOCK_FIELDS) == set(best["schedule"].keys())
    assert set(best["leg_configs"].keys()) == {"EURUSD", "TESTGBP"}
    assert set(TUNABLE_FIELDS) >= set(best["leg_configs"]["EURUSD"].keys())
    assert isinstance(best["objective"], float)
    assert "recovery_factor" in best["joint_metrics"]

    completed_objectives = [t["objective"] for t in out["trials"] if t["state"] == "COMPLETE"]
    assert best["objective"] == max(completed_objectives)

    # --- (4) before/after comparison, cross-checked against an
    # INDEPENDENT direct call on the unmodified basket ---
    direct_legs = build_legs_from_configs(configs, datetime(2025, 1, 1), datetime(2025, 1, 2),
                                          **_BASKET_KWARGS)
    direct_results = run_portfolio(direct_legs, deposit=DEPOSIT)
    direct_metrics = compute_metrics(joint_cycles(direct_results), reference_deposit=DEPOSIT)

    assert out["baseline"]["joint_metrics"]["recovery_factor"] == direct_metrics.get("recovery_factor")
    assert out["baseline"]["joint_metrics"]["net_profit"] == direct_metrics.get("net_profit")
    assert out["baseline"]["joint_metrics"]["trades"] == direct_metrics.get("trades", 0)
    for sym in ("EURUSD", "TESTGBP"):
        assert out["baseline"]["windows"][sym] == {
            f: getattr(configs[sym], f) for f in tbo.DEFAULT_BLOCK_FIELDS}
        assert out["baseline"]["leg_configs"][sym] == {f: getattr(configs[sym], f) for f in TUNABLE_FIELDS}

    assert out["improved"] == (best["objective"] > out["baseline"]["objective"])


def test_apply_to_subset_leaves_other_leg_completely_untouched(monkeypatch):
    """apply_to={"EURUSD"} - TESTGBP must be byte-identical (including its
    OWN block-window fields) on every single call, not just its non-block
    fields; proves apply_to genuinely scopes which legs the search reaches,
    not merely which legs get reported."""
    _patch_io(monkeypatch)
    calls: list = []
    _spy_build_legs_from_configs(monkeypatch, calls)

    configs = _configs()
    out = tbo.optimize_trading_blocks(
        configs, datetime(2025, 1, 1), datetime(2025, 1, 2), 4,
        apply_to={"EURUSD"}, deposit=DEPOSIT, seed=3, **_BASKET_KWARGS,
    )

    assert out["apply_to"] == ["EURUSD"]
    assert "TESTGBP" not in out["baseline"]["windows"]
    assert "TESTGBP" not in out["best"]["leg_configs"] if out["best"] else True

    original_testgbp = dataclasses.asdict(configs["TESTGBP"])
    for call in calls:
        assert call["TESTGBP"] == original_testgbp


def test_baseline_windows_read_off_each_legs_own_current_config(monkeypatch):
    """baseline["windows"] reports each applied leg's OWN current
    block_fields values (not a forced-uniform baseline) - checked by giving
    the two legs genuinely DIFFERENT starting weekly windows."""
    _patch_io(monkeypatch)

    configs = _configs()
    configs["EURUSD"] = dataclasses.replace(configs["EURUSD"], trade_start_hour=2)
    configs["TESTGBP"] = dataclasses.replace(configs["TESTGBP"], trade_start_hour=5)

    out = tbo.optimize_trading_blocks(
        configs, datetime(2025, 1, 1), datetime(2025, 1, 2), 1,
        deposit=DEPOSIT, seed=1, **_BASKET_KWARGS,
    )

    assert out["baseline"]["windows"]["EURUSD"]["trade_start_hour"] == 2
    assert out["baseline"]["windows"]["TESTGBP"]["trade_start_hour"] == 5
