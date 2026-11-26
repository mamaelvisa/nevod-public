"""Ground truth for grid_step_pips() is transcribed directly from
logic/test/test_grid_step_calc.mqh (the EA's own MQL test vectors for
calc_grid_step::get()), not hand-derived - if this ever needs updating,
re-check that file first."""

from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tiers import grid_step_pips, lot_factor, tp_pips, tp_type_for


def _grid_stop_settings() -> EngineSettings:
    return EngineSettings(
        grid_step=19,
        grid_level=5,
        grid_value=3,
        grid_level2=7,
        grid_level2_add_pips=4,
        grid_level3=9,
        grid_level3_add_pips=5,
        grid_stop=11,
    )


def test_grid_step_matches_mql_test_vectors():
    s = _grid_stop_settings()
    # for_check[i] compared against get(settings, i+1) for i in 1..11,
    # exactly as logic/test/test_grid_step_calc.mqh::test_grid_stop() does.
    expected_by_lvl = {
        2: 19, 3: 19, 4: 19,
        5: 22, 6: 25, 7: 29, 8: 33, 9: 38, 10: 43,
        11: 48, 12: 48,  # 12 capped by grid_stop=11
    }
    for lvl, expected in expected_by_lvl.items():
        assert grid_step_pips(s, lvl) == expected, f"lvl={lvl}"


def test_grid_step_below_first_tier_stays_at_base():
    s = _grid_stop_settings()
    assert grid_step_pips(s, 1) == 19


def test_lot_factor_below_multi_lots_level1_is_neutral():
    s = EngineSettings(multi_lots_level1=3, multi_lots_factor=1.4)
    assert lot_factor(s, 1) == 1.0
    assert lot_factor(s, 2) == 1.0


def test_lot_factor_at_and_above_multi_lots_level1():
    s = EngineSettings(multi_lots_level1=3, multi_lots_factor=1.4, mult_stop=0)
    assert lot_factor(s, 3) == 1.4
    assert lot_factor(s, 5) == 1.4  # tier 1 has no per-level escalation, stays flat


def test_lot_factor_respects_mult_stop_cap():
    s = EngineSettings(multi_lots_level1=3, multi_lots_factor=1.4, mult_stop=4)
    # lvl 10 should behave identically to lvl 4 (the cap), matching
    # calc_lot::get_factor's "if (mult_stop != 0 && mult_stop < lvl) lvl = mult_stop"
    assert lot_factor(s, 10) == lot_factor(s, 4)


def test_tp_type_switches_to_no_loss_past_level3():
    s = EngineSettings(tp_type="tp_avg", take_proffit_level3=8)
    assert tp_type_for(s, 7) == "tp_avg"
    assert tp_type_for(s, 8) == "tp_level_without_loss"


def test_tp_type_disabled_level3_never_switches():
    s = EngineSettings(tp_type="tp_avg", take_proffit_level3=0)
    assert tp_type_for(s, 999) == "tp_avg"


def test_tp_pips_tier1_correction():
    s = EngineSettings(take_proffit=36, take_proffit_level1=6, take_proffit_level1_corr=2)
    assert tp_pips(s, 5) == 36  # below tier1 threshold
    assert tp_pips(s, 6) == 38  # 36 + 2*(6+1-6)
    assert tp_pips(s, 7) == 40  # 36 + 2*(7+1-6)
