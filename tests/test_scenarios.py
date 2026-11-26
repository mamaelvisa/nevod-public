import os

import pytest

from python_bridge.catalog import HypothesisRegistry, RunCatalog, ScenarioRegistry, scenario_to_optimize_kwargs
from python_bridge.catalog.scenarios import DEFAULT_RECIPE
from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS


def _make_scenario(reg: ScenarioRegistry, **overrides) -> str:
    kwargs = dict(
        title="ADX gate off, wide grid-step sweep on XAUUSD",
        symbol="XAUUSD",
        date_from="2025-01-01",
        date_to="2025-08-30",
        description="testing whether disabling the ADX gate improves recovery factor",
    )
    kwargs.update(overrides)
    return reg.create_scenario(**kwargs)


def test_create_scenario_writes_a_readable_document(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg)
    doc = reg.get_document(sid)

    assert doc["scenario_id"] == sid
    assert doc["kind"] == "scenario"
    assert doc["title"] == "ADX gate off, wide grid-step sweep on XAUUSD"
    assert doc["symbol"] == "XAUUSD"
    assert doc["date_from"] == "2025-01-01"
    assert doc["date_to"] == "2025-08-30"
    assert doc["hypothesis_id"] is None
    assert doc["updated_at"] is None
    assert list(doc["active_fields"]) == list(DEFAULT_ACTIVE_FIELDS)
    assert doc["baseline_overrides"] is None
    assert doc["recipe"] == DEFAULT_RECIPE


def test_created_document_is_sealed(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg)
    doc = reg.get_document(sid)
    assert "checksum" in doc
    assert "worker" in doc
    assert "nick" in doc["worker"]


def test_filename_encodes_symbol_and_title(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg)
    files = [f for f in os.listdir(tmp_path) if sid in f]
    assert len(files) == 1
    assert files[0].startswith("SCN_XAUUSD_ADX_gate_off")


def test_scenario_usable_with_no_hypothesis_link(tmp_path):
    """U4: a scenario must be creatable/usable without any hypothesis
    context at all - hypothesis_id is genuinely optional, not just
    nullable-but-expected."""
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg)  # no hypothesis_id passed
    doc = reg.get_document(sid)
    assert doc["hypothesis_id"] is None

    df = reg.query_by_hypothesis("nonexistent")
    assert df.empty

    all_df = reg.all_scenarios()
    assert sid in list(all_df["scenario_id"])


def test_create_scenario_with_hypothesis_link(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg, hypothesis_id="hyp123")
    doc = reg.get_document(sid)
    assert doc["hypothesis_id"] == "hyp123"

    linked = reg.query_by_hypothesis("hyp123")
    assert list(linked["scenario_id"]) == [sid]


def test_create_scenario_rejects_unknown_active_field(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    with pytest.raises(ValueError):
        _make_scenario(reg, active_fields=["not_a_real_field"])


def test_create_scenario_rejects_unknown_baseline_override_field(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    with pytest.raises(ValueError):
        _make_scenario(reg, baseline_overrides={"not_a_real_field": 1.0})


def test_create_scenario_rejects_unknown_recipe_field(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    with pytest.raises(ValueError):
        _make_scenario(reg, recipe={"not_a_real_recipe_flag": True})


def test_create_scenario_with_custom_recipe_merges_over_defaults(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg, recipe={"enable_swap": True, "enable_commission": True})
    doc = reg.get_document(sid)
    assert doc["recipe"]["enable_swap"] is True
    assert doc["recipe"]["enable_commission"] is True
    # untouched keys keep DEFAULT_RECIPE's value
    assert doc["recipe"]["leverage"] == DEFAULT_RECIPE["leverage"]
    assert doc["recipe"]["skip_dedup"] == DEFAULT_RECIPE["skip_dedup"]


def test_create_scenario_with_baseline_overrides(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg, baseline_overrides={"max_lot_base_buy": 5.0})
    doc = reg.get_document(sid)
    assert doc["baseline_overrides"] == {"max_lot_base_buy": 5.0}


def test_update_scenario_partial_recipe_merge(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg, recipe={"enable_swap": True})

    reg.update_scenario(sid, recipe={"enable_commission": True})

    doc = reg.get_document(sid)
    assert doc["recipe"]["enable_swap"] is True  # kept from the first create
    assert doc["recipe"]["enable_commission"] is True  # newly set
    assert doc["updated_at"] is not None


def test_update_scenario_replaces_active_fields_and_renames_file(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg)
    old_files = set(os.listdir(tmp_path))

    reg.update_scenario(sid, title="renamed scenario", n_trials=500,
                         active_fields=["max_lot_base_buy", "max_lot_base_sell"])

    doc = reg.get_document(sid)
    assert doc["title"] == "renamed scenario"
    assert doc["n_trials"] == 500
    assert doc["active_fields"] == ["max_lot_base_buy", "max_lot_base_sell"]

    new_files = set(os.listdir(tmp_path)) - {"registry.sqlite3"}
    old_json_files = old_files - {"registry.sqlite3"}
    assert new_files != old_json_files
    assert any(f.startswith("SCN_XAUUSD_renamed_scenario") for f in new_files)


def test_update_scenario_rejects_protected_field(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg)
    with pytest.raises(ValueError):
        reg.update_scenario(sid, scenario_id="something-else")
    with pytest.raises(ValueError):
        reg.update_scenario(sid, created_at="2000-01-01T00:00:00+00:00")


def test_update_scenario_rejects_unknown_active_field(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg)
    with pytest.raises(ValueError):
        reg.update_scenario(sid, active_fields=["totally_bogus_field"])


def test_query_by_symbol(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    xau_id = _make_scenario(reg, symbol="XAUUSD", title="xau scenario")
    eur_id = _make_scenario(reg, symbol="EURUSD", title="eur scenario")

    xau_df = reg.query_by_symbol("XAUUSD")
    eur_df = reg.query_by_symbol("EURUSD")

    assert list(xau_df["scenario_id"]) == [xau_id]
    assert list(eur_df["scenario_id"]) == [eur_id]


def test_all_scenarios(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    _make_scenario(reg, title="s1")
    _make_scenario(reg, title="s2")
    df = reg.all_scenarios()
    assert len(df) == 2


def test_unknown_scenario_id_raises_keyerror(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    with pytest.raises(KeyError):
        reg.get_document("nonexistent")


def test_rebuild_index_reconstructs_from_documents_alone(tmp_path):
    reg = ScenarioRegistry(str(tmp_path))
    sid = _make_scenario(reg, hypothesis_id="hyp1")
    reg.update_scenario(sid, n_trials=999)
    reg.close()

    os.remove(os.path.join(tmp_path, "registry.sqlite3"))

    reg2 = ScenarioRegistry(str(tmp_path))
    count = reg2.rebuild_index()
    assert count == 1

    df = reg2.all_scenarios()
    assert df.iloc[0]["scenario_id"] == sid
    assert df.iloc[0]["hypothesis_id"] == "hyp1"

    doc = reg2.get_document(sid)
    assert doc["n_trials"] == 999


def test_scenario_to_optimize_kwargs_translates_the_document():
    reg_doc = {
        "schema_version": 1,
        "kind": "scenario",
        "scenario_id": "abc123",
        "title": "t",
        "description": "",
        "created_at": "2026-07-12T00:00:00+00:00",
        "updated_at": None,
        "hypothesis_id": None,
        "symbol": "XAUUSD",
        "timeframe": "H1",
        "date_from": "2025-01-01",
        "date_to": "2025-08-30",
        "direction": "both",
        "n_trials": 200,
        "seed": 42,
        "use_probe": False,
        "deposit": 10000.0,
        "margin_safety_fraction": 0.5,
        "grace_period_days": 90,
        "active_fields": ["max_lot_base_buy", "max_lot_base_sell"],
        "baseline_overrides": {"max_lot_base_buy": 5.0},
        "recipe": dict(DEFAULT_RECIPE),
    }

    kwargs = scenario_to_optimize_kwargs(reg_doc, catalog_dir="/tmp/some_catalog")

    assert kwargs["symbol"] == "XAUUSD"
    assert kwargs["catalog_dir"] == "/tmp/some_catalog"
    assert kwargs["active_fields"] == ("max_lot_base_buy", "max_lot_base_sell")
    assert kwargs["n_trials"] == 200
    assert kwargs["leverage"] == DEFAULT_RECIPE["leverage"]
    assert kwargs["account_leverage"] == DEFAULT_RECIPE["account_leverage"]
    assert kwargs["enable_swap"] == DEFAULT_RECIPE["enable_swap"]

    # date strings become real datetimes
    import datetime as _dt
    assert isinstance(kwargs["date_from"], _dt.datetime)
    assert kwargs["date_from"] == _dt.datetime(2025, 1, 1)
    assert kwargs["date_to"] == _dt.datetime(2025, 8, 30)

    # baseline_overrides -> a real SupervisorConfig with the override applied
    baseline = kwargs["baseline"]
    assert baseline is not None
    assert baseline.max_lot_base_buy == 5.0

    # infra fields are NOT part of the translated kwargs
    for infra_field in ("scratch_dir", "max_workers", "remote_host"):
        assert infra_field not in kwargs


def test_scenario_to_optimize_kwargs_none_baseline_when_no_overrides():
    reg_doc = {
        "symbol": "XAUUSD", "timeframe": "H1", "date_from": "2025-01-01", "date_to": "2025-08-30",
        "direction": "both", "n_trials": 10, "seed": 1, "use_probe": False, "deposit": 10000.0,
        "margin_safety_fraction": 0.5, "grace_period_days": 90,
        "active_fields": list(DEFAULT_ACTIVE_FIELDS), "baseline_overrides": None,
        "recipe": dict(DEFAULT_RECIPE),
    }
    kwargs = scenario_to_optimize_kwargs(reg_doc, catalog_dir="/tmp/cat")
    assert kwargs["baseline"] is None


def test_shares_registry_sqlite3_with_run_catalog_and_hypothesis_registry(tmp_path):
    """All three registries point at the same root_dir/registry.sqlite3
    (store.py's "kind" discriminator) - creating one kind must not disturb
    the others' tables/rows."""
    run_cat = RunCatalog(str(tmp_path))
    hyp_reg = HypothesisRegistry(str(tmp_path))
    scn_reg = ScenarioRegistry(str(tmp_path))

    assert run_cat.db_path == hyp_reg.db_path == scn_reg.db_path

    config = dict(
        grid_step_base_pips_buy=36, grid_step_base_pips_sell=36,
        take_proffit_base_pips_buy=19, take_proffit_base_pips_sell=19,
        multi_lots_factor_base_buy=1.6746, multi_lots_factor_base_sell=1.6746,
        mult_stop_base_buy=5, mult_stop_base_sell=5,
        max_lot_base_buy=9.68, max_lot_base_sell=9.68,
        adx_trend_threshold=21.89, adx_release_threshold=13.45,
    )
    run_id = run_cat.create_run("EURUSD", "BS", config)
    hid = hyp_reg.create_hypothesis("does grid_step matter")
    sid = _make_scenario(scn_reg, hypothesis_id=hid)

    assert len(run_cat.all_runs()) == 1
    assert len(hyp_reg.all_hypotheses()) == 1
    assert len(scn_reg.all_scenarios()) == 1

    scn_doc = scn_reg.get_document(sid)
    assert scn_doc["kind"] == "scenario"
    assert scn_doc["hypothesis_id"] == hid


def test_rebuild_index_on_a_shared_directory_does_not_crash_on_any_kind(tmp_path):
    """Real bug class (see test_hypotheses.py's counterpart test):
    RunCatalog.rebuild_index() used to crash when a hypothesis card shared
    its directory, fixed by filtering on "kind". A THIRD kind (scenario) in
    the same directory is exactly the case that could reopen this if any of
    the three registries' rebuild_index() doesn't filter by "kind" - this
    test locks the fix in from all three sides at once."""
    config = dict(
        grid_step_base_pips_buy=36, grid_step_base_pips_sell=36,
        take_proffit_base_pips_buy=19, take_proffit_base_pips_sell=19,
        multi_lots_factor_base_buy=1.6746, multi_lots_factor_base_sell=1.6746,
        mult_stop_base_buy=5, mult_stop_base_sell=5,
        max_lot_base_buy=9.68, max_lot_base_sell=9.68,
        adx_trend_threshold=21.89, adx_release_threshold=13.45,
    )
    run_cat = RunCatalog(str(tmp_path))
    hyp_reg = HypothesisRegistry(str(tmp_path))
    scn_reg = ScenarioRegistry(str(tmp_path))

    run_cat.create_run("EURUSD", "BS", config)
    hyp_reg.create_hypothesis("does grid_step matter")
    _make_scenario(scn_reg)

    assert run_cat.rebuild_index() == 1     # only the run document
    assert hyp_reg.rebuild_index() == 1     # only the hypothesis document
    assert scn_reg.rebuild_index() == 1     # only the scenario document

    assert len(run_cat.all_runs()) == 1
    assert len(hyp_reg.all_hypotheses()) == 1
    assert len(scn_reg.all_scenarios()) == 1
