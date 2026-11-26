import optuna

from python_bridge.config import TUNABLE_FIELDS
from python_bridge.search_space import ea_name_for
from python_bridge.staged_search import (
    field_importance_proxy,
    merged_importance,
    plan_stages,
    study_importance,
)


def _write_set(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- ea_name_for() (search_space.py) - the field-name bridge staged_search
# leans on for its author-armed proxy ---

def test_ea_name_for_resolves_dynamic_per_side_field():
    assert ea_name_for("grid_step_base_pips_buy") == "GridStep"
    assert ea_name_for("max_lot_base_sell") == "MaxLotCoef"


def test_ea_name_for_resolves_static_per_side_and_guard_and_global():
    assert ea_name_for("mult_start_base_buy") == "MultStart"  # PER_SIDE_EA_INPUTS
    assert ea_name_for("guard_bite_interval_sec") == "BiteOrder_IntervalSec"  # _GUARD_EA_NAMES
    assert ea_name_for("gap_max_stop_orders") == "GapMaxStopOrders"  # _GLOBAL_EA_NAMES


def test_ea_name_for_returns_none_for_unmappable_fields():
    # coupled ADX/probe fields - genuinely Nevod-only, no real .set-file
    # input at all (confirmed 2026-07-12 against every .set file in this
    # repo - see search_space.py's _SETKA_ORDER comment).
    assert ea_name_for("adx_trend_threshold") is None
    assert ea_name_for("probe_level_threshold") is None


def test_ea_name_for_resolves_intraday_window_fields():
    # 2026-07-12: these WERE unmapped (macro-generated name the harvester's
    # own regex parser didn't recognize) until search_space.py grew a
    # dedicated regex resolver for the GUI's Setka-order parameter picker -
    # real .set-file names, not the harvester's evidence-scoring concern.
    assert ea_name_for("intraday_first_order_window1_start_hour") == "IntraDay1StartHour"


# --- field_importance_proxy() - real .set-library evidence, no simulated numbers ---

def test_field_importance_proxy_ranks_armed_fields_higher(tmp_path):
    _write_set(tmp_path / "a.set", [
        "S_GridStep=20||10||1||60||Y",
        "B_GridStep=20||10||1||60||Y",
        "B_MaxLotCoef=5||1||1||20||N",   # recorded but never armed
    ])
    scores = field_importance_proxy(
        sets_dir=str(tmp_path),
        fields=("grid_step_base_pips_buy", "max_lot_base_buy", "mult_stop_base_buy"),
    )
    assert scores["grid_step_base_pips_buy"] > scores["max_lot_base_buy"] > 0
    # never mentioned anywhere in the library -> explicit zero, not missing
    assert scores["mult_stop_base_buy"] == 0.0
    assert set(scores) == {"grid_step_base_pips_buy", "max_lot_base_buy", "mult_stop_base_buy"}


def test_field_importance_proxy_unmapped_field_scores_zero(tmp_path):
    _write_set(tmp_path / "a.set", ["S_GridStep=20||10||1||60||Y"])
    scores = field_importance_proxy(sets_dir=str(tmp_path), fields=("adx_trend_threshold",))
    assert scores == {"adx_trend_threshold": 0.0}


def test_field_importance_proxy_empty_library_scores_everything_zero(tmp_path):
    scores = field_importance_proxy(
        sets_dir=str(tmp_path),
        fields=("grid_step_base_pips_buy", "max_lot_base_buy"),
    )
    assert scores == {"grid_step_base_pips_buy": 0.0, "max_lot_base_buy": 0.0}


# --- study_importance() - real optuna fANOVA, thin wrapper ---

def test_study_importance_matches_raw_optuna_call():
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=1))

    def objective(trial):
        a = trial.suggest_float("a", 0.0, 10.0)
        b = trial.suggest_float("b", 0.0, 10.0)
        return a * 5 + b * 0.01  # a should dominate importance

    study.optimize(objective, n_trials=25)

    # fANOVA's default evaluator randomizes its internal tree ensemble per
    # call (no shared seed) - pass matching seeded evaluators to both sides
    # so this test is a real, but DETERMINISTIC, comparison against optuna's
    # own function, not a flaky closeness check.
    evaluator_factory = optuna.importance.FanovaImportanceEvaluator
    result = study_importance(study, evaluator=evaluator_factory(seed=0))
    raw = optuna.importance.get_param_importances(study, evaluator=evaluator_factory(seed=0))

    assert set(result) == {"a", "b"}
    assert result["a"] > result["b"]
    assert result == raw


# --- merged_importance() - measured evidence beats the proxy ---

def test_merged_importance_measured_overrides_proxy_ranking():
    proxy = {"a": 0.5, "b": 5.0}  # proxy alone would rank b first
    merged = merged_importance(proxy, measured={"a": 0.9})
    assert merged["a"] > merged["b"]  # real evidence on "a" flips the order


def test_merged_importance_no_measured_is_a_passthrough():
    proxy = {"a": 0.5, "b": 5.0}
    assert merged_importance(proxy) == proxy
    assert merged_importance(proxy, measured=None) == proxy


# --- plan_stages() - the actual staging logic ---

def test_plan_stages_orders_by_importance_and_chunks():
    fields = ("a", "b", "c", "d", "e")
    importance = {"a": 5, "b": 4, "c": 3, "d": 2, "e": 1}
    stages = plan_stages(importance, fields=fields, stage_size=2, guards_last=False)
    assert stages == [("a", "b"), ("c", "d"), ("e",)]


def test_plan_stages_ties_break_alphabetically_for_determinism():
    fields = ("z", "a", "m")
    stages = plan_stages({}, fields=fields, stage_size=3, guards_last=False)
    assert stages == [("a", "m", "z")]


def test_plan_stages_defers_guard_fields_to_a_trailing_stage_by_default():
    fields = ("guard_bite_interval_sec", "grid_step_base_pips_buy", "max_lot_base_buy")
    # guard field scores HIGHEST but must still land last (fast worker can't sample it)
    importance = {"guard_bite_interval_sec": 100.0, "grid_step_base_pips_buy": 1.0, "max_lot_base_buy": 2.0}
    stages = plan_stages(importance, fields=fields, stage_size=2)
    assert stages[-1] == ("guard_bite_interval_sec",)
    assert "guard_bite_interval_sec" not in stages[0]


def test_plan_stages_guards_last_false_interleaves_by_importance():
    fields = ("guard_bite_interval_sec", "grid_step_base_pips_buy")
    importance = {"guard_bite_interval_sec": 100.0, "grid_step_base_pips_buy": 1.0}
    stages = plan_stages(importance, fields=fields, stage_size=2, guards_last=False)
    assert stages == [("guard_bite_interval_sec", "grid_step_base_pips_buy")]


def test_plan_stages_exclude_drops_fields_entirely():
    fields = ("a", "b", "c")
    stages = plan_stages({}, fields=fields, stage_size=3, exclude=("b",), guards_last=False)
    assert stages == [("a", "c")]


def test_plan_stages_covers_every_tunable_field_exactly_once():
    """Regression guard: whatever TUNABLE_FIELDS grows to next, the planner
    must partition it completely - no field silently dropped, none duplicated."""
    stages = plan_stages({}, fields=TUNABLE_FIELDS, stage_size=8)
    flat = [f for stage in stages for f in stage]
    assert sorted(flat) == sorted(TUNABLE_FIELDS)
    assert len(flat) == len(set(flat)) == len(TUNABLE_FIELDS)


def test_plan_stages_default_stage_size_is_eight():
    stages = plan_stages({}, fields=tuple(f"f{i}" for i in range(20)), guards_last=False)
    assert [len(s) for s in stages] == [8, 8, 4]
