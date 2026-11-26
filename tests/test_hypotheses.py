import os

import pytest

from python_bridge.catalog import HypothesisRegistry, RunCatalog


def test_create_hypothesis_writes_a_readable_document(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("does ADX gating help XAUUSD", description="testing adx_trend_threshold")
    doc = reg.get_document(hid)
    assert doc["hypothesis_id"] == hid
    assert doc["kind"] == "hypothesis"
    assert doc["title"] == "does ADX gating help XAUUSD"
    assert doc["description"] == "testing adx_trend_threshold"
    assert doc["status"] == "open"
    assert doc["closed_at"] is None
    assert doc["linked_run_ids"] == []
    assert doc["verdict"] is None
    assert doc["blacklists"] == []


def test_created_document_is_sealed(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("some hypothesis")
    doc = reg.get_document(hid)
    assert "checksum" in doc
    assert "worker" in doc
    assert "nick" in doc["worker"]


def test_filename_encodes_status_and_title(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("does ADX gating help XAUUSD")
    files = [f for f in os.listdir(tmp_path) if hid in f]
    assert len(files) == 1
    assert files[0].startswith("HYP_open_does_ADX_gating_help_XAUUSD")


def test_link_run_appends_run_id_and_is_idempotent(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("some hypothesis")

    reg.link_run(hid, "run1")
    reg.link_run(hid, "run2")
    reg.link_run(hid, "run1")  # duplicate, should not appear twice in the JSON list

    doc = reg.get_document(hid)
    assert doc["linked_run_ids"] == ["run1", "run2"]


def test_close_hypothesis_sets_verdict_and_renames_file(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("does ADX gating help XAUUSD")
    old_files = set(os.listdir(tmp_path))

    reg.close_hypothesis(hid, verdict="yes, adx_trend_threshold > 20 improves recovery factor")

    doc = reg.get_document(hid)
    assert doc["status"] == "closed"
    assert doc["verdict"] == "yes, adx_trend_threshold > 20 improves recovery factor"
    assert doc["closed_at"] is not None

    new_files = set(os.listdir(tmp_path)) - {"registry.sqlite3"}
    old_json_files = old_files - {"registry.sqlite3"}
    assert new_files != old_json_files
    assert list(new_files)[0].startswith("HYP_closed_")


def test_reclosing_overwrites_verdict(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("some hypothesis")
    reg.close_hypothesis(hid, verdict="first verdict")
    reg.close_hypothesis(hid, verdict="corrected verdict")

    doc = reg.get_document(hid)
    assert doc["verdict"] == "corrected verdict"


def test_query_by_status(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    open_id = reg.create_hypothesis("open one")
    closed_id = reg.create_hypothesis("closed one")
    reg.close_hypothesis(closed_id, verdict="done")

    open_df = reg.query_by_status("open")
    closed_df = reg.query_by_status("closed")

    assert list(open_df["hypothesis_id"]) == [open_id]
    assert list(closed_df["hypothesis_id"]) == [closed_id]


def test_all_hypotheses(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    reg.create_hypothesis("h1")
    reg.create_hypothesis("h2")
    df = reg.all_hypotheses()
    assert len(df) == 2


def test_blacklist_set_and_check(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("aggressive grid blows the account")
    reg.blacklist_set(hid, "abc123def456", reason="stopped out under stress")

    hits = reg.check_blacklist("abc123def456")
    assert len(hits) == 1
    assert hits[0]["hypothesis_id"] == hid
    assert hits[0]["reason"] == "stopped out under stress"
    assert hits[0]["status"] == "open"

    assert reg.check_blacklist("not_a_blacklisted_hash") == []


def test_blacklist_visible_from_multiple_hypotheses(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    h1 = reg.create_hypothesis("h1")
    h2 = reg.create_hypothesis("h2")
    reg.blacklist_set(h1, "shared_hash", reason="reason one")
    reg.blacklist_set(h2, "shared_hash", reason="reason two")

    hits = reg.check_blacklist("shared_hash")
    assert {h["hypothesis_id"] for h in hits} == {h1, h2}


def test_rebuild_index_reconstructs_from_documents_alone(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    hid = reg.create_hypothesis("some hypothesis")
    reg.link_run(hid, "run1")
    reg.blacklist_set(hid, "some_hash", reason="bad")
    reg.close_hypothesis(hid, verdict="confirmed")
    reg.close()

    os.remove(os.path.join(tmp_path, "registry.sqlite3"))

    reg2 = HypothesisRegistry(str(tmp_path))
    count = reg2.rebuild_index()
    assert count == 1

    df = reg2.all_hypotheses()
    assert df.iloc[0]["hypothesis_id"] == hid
    assert df.iloc[0]["status"] == "closed"

    hits = reg2.check_blacklist("some_hash")
    assert len(hits) == 1


def test_shares_registry_sqlite3_with_run_catalog(tmp_path):
    """Both RunCatalog and HypothesisRegistry point at the same
    root_dir/registry.sqlite3 - the "same catalog directory" the kind
    discriminator (store.py, 2026-07-12) was built for. Creating one kind
    must not disturb the other's table/rows."""
    run_cat = RunCatalog(str(tmp_path))
    hyp_reg = HypothesisRegistry(str(tmp_path))

    assert run_cat.db_path == hyp_reg.db_path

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
    hyp_reg.link_run(hid, run_id)

    assert len(run_cat.all_runs()) == 1
    assert len(hyp_reg.all_hypotheses()) == 1

    doc = hyp_reg.get_document(hid)
    assert doc["linked_run_ids"] == [run_id]

    run_doc = run_cat.get_document(run_id)
    assert run_doc["kind"] == "run"


def test_unknown_hypothesis_id_raises_keyerror(tmp_path):
    reg = HypothesisRegistry(str(tmp_path))
    with pytest.raises(KeyError):
        reg.get_document("nonexistent")


def test_rebuild_index_on_a_shared_directory_does_not_crash_on_either_kind(tmp_path):
    """Found 2026-07-12 reviewing this merge: RunCatalog.rebuild_index()
    used to scan every .json in root_dir unconditionally assuming
    doc["run_id"]/doc["config"] exist - a hypothesis document (no run_id,
    no config) in the SAME directory made it raise KeyError. Fixed in
    store.py by skipping any doc whose "kind" isn't "run" (mirrors how
    HypothesisRegistry.rebuild_index() already skipped non-"hypothesis"
    docs). This test locks that fix in from both sides."""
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
    run_cat.create_run("EURUSD", "BS", config)
    hyp_reg.create_hypothesis("does grid_step matter")

    assert run_cat.rebuild_index() == 1  # only the run document
    assert hyp_reg.rebuild_index() == 1  # only the hypothesis document
    assert len(run_cat.all_runs()) == 1
    assert len(hyp_reg.all_hypotheses()) == 1
