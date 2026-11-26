# -*- coding: utf-8 -*-
"""Per-side static-field tunables (PLAN_CORE §3 2026-07-10 + the 2026-07-11
buy/sell + EA-marked-optimizable expansion): GridStep_AddPips/Level2(_AddPips)/
MultStart/MultLevel2/MultCorr and every other field the EA marks `input`
(not `sinput`) become independently searchable per side. The safety contract:

- defaults EQUAL the EA's shipped inputs (= EngineSettings defaults), so an
  untouched config is bit-identical to every pre-expansion run;
- every new field passes validate() (negatives / unreachable tiers refused)
  AND the margin-prune, which walks the SAME geometry the engine will trade,
  per side (мульт-параметры - главный усилитель стоп-аута);
- the sampler (search_space.suggest_config) searches a field ONLY when it's
  in active_fields (anti-drift: campaign geometry stays comparable unless
  the operator opts in - most real campaigns vary 2-4 fields);
- an MT5 verification blob emits S_/B_ input lines only for fields that
  differ from the defaults, and REAL distinct per-side values (not the
  pre-2026-07-11 same-value-on-both-sides duplication)."""

import optuna
import pytest

from python_bridge.config import (
    LADDER_BANDS,
    LADDER_STATIC_FIELDS,
    PER_SIDE_EA_INPUTS,
    PER_SIDE_STATIC_FIELDS,
    SEARCH_BANDS,
    SupervisorConfig,
    TUNABLE_FIELDS,
    per_side_engine_overrides,
    per_side_margin_overrides,
    per_side_tester_inputs,
    search_band,
)
from python_bridge.engine.settings import EngineSettings
from python_bridge.margin_check import NATIVE_MAX_OPEN_ORDERS, check
from python_bridge.search_space import suggest_config


def test_static_defaults_equal_ea_shipped_inputs():
    """The neutrality invariant: a config that never touches the static
    per-side fields builds an EngineSettings identical to the dataclass
    defaults, on BOTH sides."""
    cfg = SupervisorConfig(symbol="EURUSD")
    defaults = EngineSettings()
    for side in ("buy", "sell"):
        for eng_field, value in per_side_engine_overrides(cfg, side).items():
            assert value == getattr(defaults, eng_field), (side, eng_field)


def test_ladder_fields_are_a_subset_of_per_side_static_fields():
    for f in LADDER_STATIC_FIELDS:
        assert f in PER_SIDE_STATIC_FIELDS
        assert f"{f}_buy" in TUNABLE_FIELDS and f"{f}_sell" in TUNABLE_FIELDS
        assert f in PER_SIDE_EA_INPUTS


# open_first_order_base/pause_on_close_base/mult_type_base (task #105
# field audit, 2026-07-19): deliberately excluded from TUNABLE_FIELDS on
# purpose (see that tuple's own module-docstring rationale - the author
# never lets an optimizer choose these), but still real, static, per-side
# fields a .set can set - see PER_SIDE_STATIC_FIELDS' own comment.
# Т80 (2026-08-14): the basket-depth trigger and its re-entry gate are
# excluded from TUNABLE_FIELDS BY DESIGN, and the design says why in as many
# words - the operator's acceptance requirement is that the report show WHY
# that k, "то есть таблица глубина -> доля висяков -> цена вмешательства для
# инструмента, а не подобранный перебором максимум". Handing k to Optuna as
# one more axis is precisely the thing the task forbids. They are still real
# per-side static fields the engine has to receive.
#
# T-167 (2026-08-26) RETIRED HALF OF THAT EXCLUSION, and the reason it was
# safe to retire is worth stating: the Т80 argument above is about a REPORT
# ("show why that k"), and that report has since been paid for - T-101's
# depth table, T-131's knee sweep, T-150's threshold ladder, T-162's gold
# ladder. What remains unpaid is the opposite: a campaign cannot combine
# these exits with the geometry it already tunes, and no A/B sweep can.
# So close_basket_at_level_base and close_basket_at_floating_money_base are
# now TUNABLE - while staying nevod-only, un-exportable, and stamped by
# setka_incompatibility_reasons(); see tests/test_t167_exit_axes_search.py::
# test_searchable_does_not_mean_exportable, which is the half of the old
# design that MUST hold.
_DELIBERATELY_NOT_TUNABLE = {"open_first_order_base", "pause_on_close_base", "mult_type_base",
                             # the re-entry gate of the Т80 depth close and
                             # the T-134 decay pair stay OUT: unlike the two
                             # axes above, no measurement names a range for
                             # any of them, and an invented band is exactly
                             # what T-167 refused to add.
                             "reopen_after_depth_close_hours_base",
                             "reopen_after_depth_close_steps_base",
                             "take_profit_decay_after_hours_base",
                             "take_profit_decay_frac_base",
                             # T-351 (18.09.2026): все пять полей частичного
                             # выхода тоже ОСТАЮТСЯ вне поиска, и по той же
                             # причине, что пара T-134 - ни одно измерение не
                             # называет непрерывной полосы ни для одного из
                             # них. Кампания T-351 перебирает НАЗВАННЫЕ руки
                             # (взвод: глубина, возраст, оба; n; режим
                             # тейка), а придуманная полоса - ровно то, что
                             # T-167 отказался заводить.
                             # T-415 (23.09.2026): своп в линии безубытка -
                             # не ось поиска, а ТРИ НАЗВАННЫХ режима
                             # (off / cost_only / both). Непрерывной полосы
                             # у строки не бывает, и придумывать её здесь -
                             # ровно то, что T-167 отказался заводить.
                             "noloss_swap_mode_base",
                             # T-362 (19.09.2026): закрытие по возрасту тоже
                             # вне поиска - полосы для возраста никто не
                             # измерял. Поле было заведено, а в оба списка
                             # этого файла не попало, и тест краснел на master
                             # с 19.09 по 23.09.
                             "close_basket_at_age_hours_base",
                             "partial_exit_close_deepest_base",
                             "partial_exit_at_level_base",
                             "partial_exit_after_hours_base",
                             "partial_exit_require_both_base",
                             "partial_exit_take_factor_base",
                             # T-514 (02.10.2026): the risk-off thresholds are
                             # not a search axis either - the lab names the lots
                             # per arm (units x the smaller first lot) and a
                             # continuous band for them is exactly what T-167
                             # refused to invent. Deliberately NOT tunable also
                             # means catalog.hashing.param_hash is blind to them
                             # (CORE_LOG T-514 names the callers).
                             "riskoff_book_lots_base",
                             "riskoff_keep_lots_base"}
# ...and the nevod-only fields have no EA input name either, because the real
# Setka has no such input - unlike max_open_orders_base, which is emitted
# separately. Listed explicitly rather than derived from the set above: since
# T-167 the two properties no longer coincide (searchable and exportable are
# independent, which is the whole point), so deriving one from the other
# would quietly re-couple them.
_NO_EA_INPUT = {"max_open_orders_base",
                "close_basket_at_level_base",
                "close_basket_at_floating_money_base",
                "reopen_after_depth_close_hours_base",
                "reopen_after_depth_close_steps_base",
                "take_profit_decay_after_hours_base",
                "take_profit_decay_frac_base",
                "partial_exit_close_deepest_base",      # T-351
                "partial_exit_at_level_base",
                "partial_exit_after_hours_base",
                "partial_exit_require_both_base",
                "partial_exit_take_factor_base",
                "riskoff_book_lots_base",               # T-514
                "riskoff_keep_lots_base",
                # T-415: у советника такого входа нет вовсе - своп в линию
                # безубытка он не кладёт, и класть его нечем.
                "noloss_swap_mode_base",
                "close_basket_at_age_hours_base"}   # T-362, входа тоже нет


def test_per_side_static_fields_are_all_tunable_and_mapped_consistently():
    for f in PER_SIDE_STATIC_FIELDS:
        if f in _DELIBERATELY_NOT_TUNABLE:
            assert f"{f}_buy" not in TUNABLE_FIELDS and f"{f}_sell" not in TUNABLE_FIELDS
        else:
            assert f"{f}_buy" in TUNABLE_FIELDS and f"{f}_sell" in TUNABLE_FIELDS
        # max_open_orders_base deliberately has no EA-input-name mapping here
        # (emitted unconditionally elsewhere, not diff-based) - see config.py.
        # The Т80 fields have none because the EA has no such input at all.
        if f not in _NO_EA_INPUT:
            assert f in PER_SIDE_EA_INPUTS
    # margin overrides = engine overrides minus multi_lots_level1/lots/
    # max_open_orders (those are margin_check's own explicit arguments)
    cfg = SupervisorConfig(symbol="EURUSD", mult_start_base_buy=5, grid_add_pips_base_buy=3)
    m = per_side_margin_overrides(cfg, "buy")
    assert "multi_lots_level1" not in m
    assert "lots" not in m
    assert "max_open_orders" not in m
    assert m["grid_value"] == 3


def test_per_side_static_fields_are_independent_by_side():
    cfg = SupervisorConfig(symbol="EURUSD", grid_add_pips_base_buy=3, grid_add_pips_base_sell=9)
    assert per_side_engine_overrides(cfg, "buy")["grid_value"] == 3
    assert per_side_engine_overrides(cfg, "sell")["grid_value"] == 9


def test_tester_inputs_emits_real_distinct_per_side_values():
    """ALWAYS explicit on every field, both sides (2026-07-11 incident - see
    per_side_tester_inputs' own docstring: a diff-based version once let a
    stale value from an EARLIER, unrelated test leak through the
    already-open Tester Settings tab and silently failed the EA's own
    OnInit consistency check, zero trades, no error)."""
    untouched = per_side_tester_inputs(SupervisorConfig(symbol="EURUSD"))
    assert untouched["B_MultStart"] == 3 and untouched["S_MultStart"] == 3  # EA default, both sides present
    assert len(untouched) > 40  # every static per-side field, not just touched ones

    cfg = SupervisorConfig(symbol="EURUSD", mult_start_base_buy=5, mult_start_base_sell=2,
                           multi_lots_level2_corr_base_buy=0.04)
    out = per_side_tester_inputs(cfg)
    assert out["B_MultStart"] == 5
    assert out["S_MultStart"] == 2
    assert out["B_MultCorr"] == 0.04


def test_validate_refuses_unreachable_static_fields_but_allows_negative_corrections():
    # 2026-07-19: negative step/mult CORRECTIONS are valid per the vendor
    # v1.54 param table ("может быть =0, >0 и даже <0" - a real AUDCHF
    # community set has MultCorrLevel3=-0.05); validate() no longer rejects
    # them (the optimizer's no-negative constraint lives in search_space).
    # An unreachable mult_start is still a genuine config error.
    ok_negatives = SupervisorConfig(symbol="EURUSD", grid_add_pips_base_buy=-1,
                                    multi_lots_level2_corr_base_buy=-0.01)
    ncorr = "\n".join(ok_negatives.validate())
    assert "grid_add_pips_base_buy" not in ncorr
    assert "multi_lots_level2_corr_base_buy" not in ncorr

    bad = SupervisorConfig(symbol="EURUSD", mult_start_base_buy=NATIVE_MAX_OPEN_ORDERS + 1)
    problems = "\n".join(bad.validate())
    assert "mult_start_base_buy" in problems and "can never actually be reached" in problems
    # the defaults are valid
    assert SupervisorConfig(symbol="EURUSD").validate() == []


def test_validate_refuses_mult_start_base_at_0_or_1():
    # real EA incident (task #61, 2026-07-16): a live release5.ex5 pass
    # with B_MultStart=0 refused to init at all ("must be > 1 и <=
    # MaxOpenOrders") - unlike the OTHER ladder tier-start fields, 0/1 is
    # NOT a valid "tier disabled" sentinel for this one specifically.
    for bad_value in (0, 1):
        problems = "\n".join(SupervisorConfig(symbol="EURUSD", mult_start_base_buy=bad_value).validate())
        assert "mult_start_base_buy" in problems and "must be > 1" in problems, bad_value
    # 2 is the real floor - must be accepted
    assert SupervisorConfig(symbol="EURUSD", mult_start_base_buy=2).validate() == []


def test_ladder_bands_mult_start_base_floor_matches_the_real_ea_minimum():
    assert LADDER_BANDS["mult_start_base"][0] == 2


def test_search_bands_carry_ladder_dimensions():
    for group in ("FX", "XAUUSD"):
        band = SEARCH_BANDS[group]
        for f in ("grid_add_pips_base", "grid_level2_add_pips_base"):
            lo, hi = band[f]
            assert 0 <= lo < hi
    for f, (lo, hi) in LADDER_BANDS.items():
        assert lo < hi
        assert lo >= 0
    # the knee-index bands must stay reachable (validate() refuses past
    # max_open_orders - a band that samples unreachable values would just
    # burn trials on guaranteed prunes)
    for f in ("mult_start_base", "grid_level2_start_base", "multi_lots_level2_start_base"):
        assert LADDER_BANDS[f][1] <= NATIVE_MAX_OPEN_ORDERS
    # anti-drift: the pip bands move only by a DATED operator decision.
    # FX epoch v2 since 2026-08-24 (T-139): 2-50 / 2-40 - the 2026-07-05
    # calibration (8-40 / 8-25) measurably cut the paying part of the take
    # axis (T-120: tp08 beat the whole in-band family; T-132: paying
    # take/step ratio 0.35-0.5). Campaigns across the epoch boundary are
    # NOT comparable. XAUUSD stays on its 2026-07-05 values.
    assert SEARCH_BANDS["FX"]["grid_step_base_pips"] == (2, 50)
    assert SEARCH_BANDS["FX"]["take_proffit_base_pips"] == (2, 40)
    assert SEARCH_BANDS["XAUUSD"]["grid_step_base_pips"] == (60, 240)
    assert SEARCH_BANDS["XAUUSD"]["take_proffit_base_pips"] == (20, 100)


def test_margin_check_walks_the_tuned_geometry():
    base_kwargs = dict(
        deposit=10000.0, leverage=500, price=1.10, base_lot=0.01,
        mult_stop=8, max_lot_coef=0.0, multi_lots_factor=1.5,
        multi_lots_level1=3, grid_step_pips_base=20, safety_fraction=0.6,
    )
    stock = check(**base_kwargs)
    # explicit defaults == omitted static fields (regression: pre-expansion numbers hold)
    explicit = check(**base_kwargs, ladder=per_side_margin_overrides(SupervisorConfig(symbol="EURUSD"), "buy"))
    assert explicit.worst_case_floating_loss_usd == stock.worst_case_floating_loss_usd
    assert explicit.pips_beyond_max_depth_to_zero_equity == stock.pips_beyond_max_depth_to_zero_equity

    # a growing step (AddPips) deepens the offsets -> bigger worst-case
    # floating loss at max depth
    wider = check(**base_kwargs, ladder={"grid_value": 10})
    assert wider.worst_case_floating_loss_usd > stock.worst_case_floating_loss_usd

    # a bigger level2 multiplier correction inflates deep-knee lots ->
    # bigger floating loss AND bigger margin
    hot = check(**base_kwargs, ladder={"multi_lots_level2": 5, "multi_lots_level2_corr": 0.3})
    assert hot.worst_case_floating_loss_usd > stock.worst_case_floating_loss_usd
    assert hot.worst_case_margin_usd > stock.worst_case_margin_usd


def _fixed_trial(fields: dict):
    return optuna.trial.FixedTrial(fields)


def test_suggest_config_samples_only_active_fields():
    fields = {
        "grid_add_pips_base_buy": 4, "grid_level2_add_pips_base_buy": 2,
        "grid_level2_start_base_buy": 9, "mult_start_base_buy": 2,
        "multi_lots_level2_start_base_buy": 12, "multi_lots_level2_corr_base_buy": 0.03,
    }
    active = tuple(fields)
    cfg = suggest_config(_fixed_trial(fields), "EURUSD", "H1", use_probe=False, active_fields=active)
    assert cfg.grid_add_pips_base_buy == 4
    assert cfg.mult_start_base_buy == 2
    assert cfg.multi_lots_level2_corr_base_buy == 0.03
    # the SELL side was never in active_fields - stays at the shipped default
    assert cfg.grid_add_pips_base_sell == SupervisorConfig(symbol="EURUSD").grid_add_pips_base_sell
    assert cfg.validate() == []


def test_suggest_config_rejects_unknown_active_field():
    with pytest.raises(ValueError):
        suggest_config(_fixed_trial({}), "EURUSD", "H1", use_probe=False,
                       active_fields=("not_a_real_field",))


def test_suggest_config_uses_baseline_for_inactive_fields():
    baseline = SupervisorConfig(symbol="EURUSD", grid_add_pips_base_sell=42)
    cfg = suggest_config(_fixed_trial({"mult_start_base_buy": 5}), "EURUSD", "H1", use_probe=False,
                         active_fields=("mult_start_base_buy",), baseline=baseline)
    assert cfg.mult_start_base_buy == 5
    assert cfg.grid_add_pips_base_sell == 42  # inherited from baseline, not the EA default


def test_suggest_config_can_sample_the_gap_ladder_and_weekly_window():
    # 2026-07-11 identity-audit follow-up fields - confirms the sampler's
    # bounds-lookup chain (search_space._bounds_for) actually resolves for
    # all 8 of them, not just that config.py accepts the values directly.
    fields = {
        "gap_max_stop_orders": 5, "gap_min_distance_from_market": 8,
        "trade_start_day": 1, "trade_start_hour": 6, "trade_start_minute": 30,
        "trade_end_day": 5, "trade_end_hour": 18, "trade_end_minute": 15,
    }
    cfg = suggest_config(_fixed_trial(fields), "EURUSD", "H1", use_probe=False,
                         active_fields=tuple(fields))
    for name, value in fields.items():
        assert getattr(cfg, name) == value
    assert cfg.validate() == []


def test_suggest_config_resolves_bounds_for_max_open_orders_base():
    # 2026-07-12 found bug: max_open_orders_base is deliberately absent
    # from PER_SIDE_EA_INPUTS (config.py's own comment - tester-emission
    # reasons, unrelated to bounds lookup), but search_space._bounds_for()
    # was ALSO using that same dict as its only per-side lookup path -
    # active_fields=("max_open_orders_base_buy",) raised KeyError, so
    # TUNABLE_FIELDS could never be sampled in full ("tune everything").
    fields = {"max_open_orders_base_buy": 40, "max_open_orders_base_sell": 25}
    cfg = suggest_config(_fixed_trial(fields), "EURUSD", "H1", use_probe=False,
                         active_fields=tuple(fields))
    assert cfg.max_open_orders_base_buy == 40
    assert cfg.max_open_orders_base_sell == 25


def test_suggest_config_samples_every_tunable_field_without_crashing():
    # the actual "крутить все ручки" scenario - every field in
    # config.TUNABLE_FIELDS at once (117 as of 2026-07-12). Real campaigns
    # never do this (search_space.py's own docstring: most vary 2-4
    # fields), but it must not raise regardless.
    study = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=1))

    def objective(trial):
        suggest_config(trial, "EURUSD", "H1", use_probe=True, active_fields=TUNABLE_FIELDS)
        return 0.0

    study.optimize(objective, n_trials=2)  # would raise KeyError before the fix


def test_gap_ladder_and_weekly_window_defaults_equal_ea_shipped_inputs():
    cfg = SupervisorConfig(symbol="EURUSD")
    defaults = EngineSettings()
    overrides = cfg.global_static_overrides()
    for eng_field in ("gap_max_order_stop", "gap_min_pips_from_market",
                     "trade_start_day", "trade_start_hour", "trade_start_minute",
                     "trade_end_day", "trade_end_hour", "trade_end_minute",
                     "min_time_step"):
        assert overrides[eng_field] == getattr(defaults, eng_field), eng_field


def test_suggest_config_can_sample_min_time_step():
    cfg = suggest_config(_fixed_trial({"min_time_step": 30}), "EURUSD", "H1", use_probe=False,
                         active_fields=("min_time_step",))
    assert cfg.min_time_step == 30
    assert cfg.validate() == []


def test_load_best_roundtrip_pulls_per_side_fields(tmp_path, monkeypatch):
    import json
    import python_bridge.write_command as write_command
    monkeypatch.setattr(write_command, "common_files_dir", lambda: str(tmp_path))
    data = {"params": {"grid_step_base_pips_buy": 19, "mult_start_base_sell": 5,
                       "grid_add_pips_base_buy": 7, "multi_lots_level2_corr_base_sell": 0.04}}
    with open(tmp_path / "setka_best_config_EURUSD.json", "w") as f:
        json.dump(data, f)
    cfg = SupervisorConfig.load_best("EURUSD")
    assert cfg.grid_step_base_pips_buy == 19
    assert cfg.mult_start_base_sell == 5
    assert cfg.grid_add_pips_base_buy == 7
    assert cfg.multi_lots_level2_corr_base_sell == 0.04
