"""T-600 E3 (18.10.2026): the static twin REFUSES a nevod-only lever instead of switching it off in silence.

THE HOLE. `SupervisorConfig.static_engine_settings` zeroes every nevod-only lever (the depth close and its re-entry gates, the take decay, the money and age closes, the partial exit, the
selective risk-off, the no-loss swap): static mode is the mode that claims identity with a .set dispatch. The static TWIN of a champion (t485_reserve.run_history(static=True) ->
run_fixed_pass(force_static=True)) goes through that mode, and the T-477 refusal reads the settings AFTER the zeroing, so a champion or a patch that carries a lever came back as a run
"with the lever" that traded without it. python_bridge.config.STATIC_OFF_LEVERS is now the one list (the method splices it in), static_off_levers(cfg) reports what a config carries of it,
and run_fixed_pass refuses force_static when the report is not empty. A patch that clears the fields says the twin is meant to run without them.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import run_fixed_pass as RFP  # noqa: E402
from python_bridge.config import PER_SIDE_STATIC_FIELDS, STATIC_OFF_LEVERS, SupervisorConfig, static_off_levers  # noqa: E402

pytestmark = pytest.mark.guard

# an armed value per lever (a value that differs from its neutral one), keyed by the ENGINE field
ARMED = {
    "close_basket_at_level": 6, "reopen_after_depth_close_hours": 2.0, "reopen_after_depth_close_steps": 1.0, "take_profit_decay_after_hours": 4.0,
    "take_profit_decay_frac": 0.5, "close_basket_at_floating_money": -50.0, "close_basket_at_age_hours": 24.0, "partial_exit_close_deepest": 1,
    "partial_exit_at_level": 5, "partial_exit_after_hours": 3.0, "partial_exit_require_both": True, "partial_exit_take_factor": 0.5,
    "riskoff_windows": [["2024-08-05T00:00", "2024-08-06T00:00"]], "riskoff_book_lots": 0.5, "riskoff_keep_lots": 0.1, "noloss_swap_mode": "both",
    "dd_lot_stress_percent": 5.0, "dd_lot_stress_factor": 2.0,   # T-693 S3, global (the config name differs)
    "dd_take_stress_percent": 5.0, "dd_take_stress_factor": 2.0,  # T-693 S3 take-side
    "take_proffit_level_age_hours": 24.0, "take_proffit_level_age_tier": 1,  # T-613 stage A
}
CFG_BASE_OF = {eng: base for base, eng in PER_SIDE_STATIC_FIELDS.items()}          # engine field -> config base name (per side: <base>_buy / <base>_sell)
GLOBAL_CFG_OF = {"dd_lot_stress_percent": "account_dd_lot_stress_percent",
                 "dd_lot_stress_factor": "account_dd_lot_stress_factor",
                 "dd_take_stress_percent": "account_dd_take_stress_percent",
                 "dd_take_stress_factor": "account_dd_take_stress_factor"}


def _config_with(**armed):
    """The config-dict fields that arm the given engine levers (BUY side for the per-side ones, the global field as it is)."""
    out = {}
    for eng, v in armed.items():
        if eng in GLOBAL_CFG_OF:
            out[GLOBAL_CFG_OF[eng]] = v
        else:
            out[("%s_buy" % CFG_BASE_OF[eng]) if eng in CFG_BASE_OF else eng] = v
    return out


def test_1_the_armed_table_covers_exactly_the_list_of_levers():
    assert set(ARMED) == set(STATIC_OFF_LEVERS), "a lever was added to (or dropped from) STATIC_OFF_LEVERS: arm it here too"
    for eng, v in ARMED.items():
        assert v != STATIC_OFF_LEVERS[eng], eng


def test_2_a_config_without_levers_reports_nothing():
    assert static_off_levers(SupervisorConfig(symbol="EURUSD")) == {}


@pytest.mark.parametrize("lever", sorted(ARMED))
def test_3_each_lever_alone_is_reported_by_name(lever):
    cfg = SupervisorConfig(symbol="EURUSD", **_config_with(**{lever: ARMED[lever]}))
    found = static_off_levers(cfg)
    assert any(k.startswith(lever + " (") for k in found), (lever, found)
    others = {k for k in found if not k.startswith(lever + " (")}
    assert not others, "arming %s alone reported %s" % (lever, others)


def test_4_the_list_is_the_list_the_method_applies():
    """The levers a config carries are exactly what static_engine_settings() drops: after the call every field of the list sits at its neutral value, whatever the config carried."""
    import numpy as np
    cfg = SupervisorConfig(symbol="EURUSD", **_config_with(**ARMED))
    s = cfg.static_engine_settings("buy", np.datetime64("2025-06-01"))
    for eng, neutral in STATIC_OFF_LEVERS.items():
        assert list(getattr(s, eng)) == neutral if isinstance(neutral, list) else getattr(s, eng) == neutral, eng
    assert len(static_off_levers(cfg)) >= len(ARMED)


def test_4b_the_neutral_riskoff_list_is_not_shared_between_sides_and_calls():
    """STATIC_OFF_LEVERS holds ONE list; the splice copies it (the critic, P3): a shared list could be mutated through one side and show up on the other."""
    import numpy as np
    cfg = SupervisorConfig(symbol="EURUSD")
    fst = np.datetime64("2025-06-01")
    a, b, c = cfg.static_engine_settings("buy", fst), cfg.static_engine_settings("sell", fst), cfg.static_engine_settings("buy", fst)
    assert a.riskoff_windows == [] and a.riskoff_windows is not b.riskoff_windows and a.riskoff_windows is not c.riskoff_windows
    assert a.riskoff_windows is not STATIC_OFF_LEVERS["riskoff_windows"]


class FakeCatalog:
    def __init__(self, config):
        self.doc = {"run_id": "rid", "config": config, "test_runs": [{"engine": "python", "period": ["2025-01-01", "2025-01-10"]}]}

    def get_document(self, run_id):
        return self.doc


def _fixed_pass(monkeypatch, config, **kw):
    reached = []

    def fake_trial(cfg, symbol, d0, d1, **kwargs):
        reached.append(kwargs)
        return {"metrics": {"net_profit": 1.0}, "stop_out": None}
    monkeypatch.setattr(RFP, "run_one_trial", fake_trial)
    RFP.run_fixed_pass(FakeCatalog(config), "rid", "EURUSD", 90000.0, "none", save=False, **kw)
    return reached


CHAMPION_LIKE = {"use_adx_gate": True, "use_probe": False, "vol_ratio_min": 0.5, "vol_ratio_max": 3.0}


def test_5_force_static_refuses_a_lever_of_the_card_and_never_reaches_the_engine(monkeypatch):
    reached = []
    monkeypatch.setattr(RFP, "run_one_trial", lambda *a, **k: reached.append(1))
    with pytest.raises(ValueError, match=r"close_basket_at_level \(buy\)=6"):
        RFP.run_fixed_pass(FakeCatalog(dict(CHAMPION_LIKE, close_basket_at_level_base_buy=6)), "rid", "EURUSD", 90000.0, "none", save=False, force_static=True)
    assert reached == []


def test_6_the_refusal_sees_a_lever_that_only_the_patch_carries(monkeypatch):
    reached = []
    monkeypatch.setattr(RFP, "run_one_trial", lambda *a, **k: reached.append(1))
    with pytest.raises(ValueError, match=r"take_profit_decay_after_hours \(buy\)=4"):
        RFP.run_fixed_pass(FakeCatalog(dict(CHAMPION_LIKE)), "rid", "EURUSD", 90000.0, "none", save=False, force_static=True, config_patch={"take_profit_decay_after_hours_base_buy": 4.0})
    assert reached == []


def test_7_a_patch_that_clears_the_lever_says_the_twin_runs_without_it(monkeypatch):
    reached = _fixed_pass(monkeypatch, dict(CHAMPION_LIKE, close_basket_at_level_base_buy=6), force_static=True, config_patch={"close_basket_at_level_base_buy": 0})
    assert len(reached) == 1 and reached[0]["static_mode"] is True


def test_8_the_other_routes_and_the_clean_twin_are_untouched(monkeypatch):
    armed = dict(CHAMPION_LIKE, close_basket_at_level_base_buy=6)
    assert _fixed_pass(monkeypatch, armed)[0]["static_mode"] is False                     # the adaptive route keeps the lever, no refusal
    assert _fixed_pass(monkeypatch, armed, force_static=False)[0]["static_mode"] is False
    assert _fixed_pass(monkeypatch, CHAMPION_LIKE, force_static=True)[0]["static_mode"] is True


def test_9_run_history_static_surfaces_the_refusal_and_the_clean_twin_reaches_the_engine(monkeypatch, tmp_path):
    """The path the lab walks: t485_reserve.run_history(static=True) -> run_fixed_pass(force_static=True)."""
    import types
    import t485_reserve as R
    import t215_realmoney as rm
    monkeypatch.setattr(R, "HIST_DIR", str(tmp_path / "hist"))
    monkeypatch.setattr(R, "ensure_signed", lambda *a, **k: "tape.parquet")
    monkeypatch.setattr(rm, "champion_of", lambda sym, root=None: {"symbol": sym, "catalog": "CAT_EFFECTIVE", "run_id": "aaaaaaaa-full-id", "source": ""})

    class Reached(Exception):
        pass

    def engine(*a, **k):
        raise Reached()
    monkeypatch.setattr(RFP, "run_one_trial", engine)
    state = {"config": dict(CHAMPION_LIKE, close_basket_at_floating_money_base_sell=-80.0)}

    class RunCatalog:
        def __init__(self, root):
            self.root = root

        def get_document(self, run_id):
            return FakeCatalog(state["config"]).doc
    fakes = {
        "t470_gauntlet": types.SimpleNamespace(ensure_bars=lambda *a, **k: None, ensure_window=lambda *a, **k: None),
        "t470_history": types.SimpleNamespace(GRACE_DAYS=21, conv_pair=lambda sym: None, CACHE=str(tmp_path / "cache")),
        "python_bridge.catalog.store": types.SimpleNamespace(RunCatalog=RunCatalog),
    }
    for k, v in fakes.items():
        monkeypatch.setitem(sys.modules, k, v)
    with pytest.raises(ValueError, match=r"close_basket_at_floating_money \(sell\)=-80"):
        R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None, sub="roll_static", static=True)
    state["config"] = dict(CHAMPION_LIKE)
    with pytest.raises(Reached):
        R.run_history("NZDUSD", "2010-01-04", "2010-01-06", log=lambda m: None, sub="roll_static", static=True)
