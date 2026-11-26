import os
import threading

import pytest

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.hashing import param_hash


def _config(**overrides):
    base = dict(
        grid_step_base_pips_buy=36, grid_step_base_pips_sell=36,
        take_proffit_base_pips_buy=19, take_proffit_base_pips_sell=19,
        multi_lots_factor_base_buy=1.6746, multi_lots_factor_base_sell=1.6746,
        mult_stop_base_buy=5, mult_stop_base_sell=5,
        max_lot_base_buy=9.68, max_lot_base_sell=9.68,
        adx_trend_threshold=21.89, adx_release_threshold=13.45,
    )
    base.update(overrides)
    return base


def test_create_run_writes_a_readable_document(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    doc = cat.get_document(run_id)
    assert doc["run_id"] == run_id
    assert doc["kind"] == "run"
    assert doc["symbol"] == "EURUSD"
    assert doc["direction"] == "BS"
    assert doc["config"]["grid_step_base_pips_buy"] == 36
    assert doc["scores"] == {"overall": None, "robustness": None, "safety": None}
    assert doc["test_runs"] == []


def test_filename_uses_na_placeholders_before_scoring(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "B", _config())
    files = os.listdir(tmp_path)
    matching = [f for f in files if run_id in f]
    assert len(matching) == 1
    assert matching[0].startswith("EURUSD_NA_NA_NA_B_")


def test_set_scores_renames_file_and_updates_registry(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "B", _config())
    old_files = set(os.listdir(tmp_path))

    cat.set_scores(run_id, overall=5.07, robustness=3.2, safety=8.0)

    new_files = set(os.listdir(tmp_path)) - {"registry.sqlite3"}
    old_json_files = old_files - {"registry.sqlite3"}
    assert new_files != old_json_files  # renamed, old name gone
    assert len(new_files) == 1
    assert list(new_files)[0].startswith("EURUSD_5.07_3.20_8.00_B_")

    df = cat.all_runs()
    row = df[df["run_id"] == run_id].iloc[0]
    assert row["overall_score"] == pytest.approx(5.07)
    assert row["robustness_score"] == pytest.approx(3.2)
    assert row["safety_score"] == pytest.approx(8.0)


def test_create_run_stamps_worker_nick_into_the_sql_registry(tmp_path):
    # real bug fixed 2026-07-12 ("ник не отображается"): the runs table
    # had no nick column at all - seal() already stamped doc["worker"]["nick"]
    # on every write, it just never made it into the fast SQL row
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    doc = cat.get_document(run_id)
    df = cat.all_runs()
    assert df.loc[df["run_id"] == run_id, "worker_nick"].iloc[0] == doc["worker"]["nick"]


def test_add_test_result_refreshes_worker_nick(tmp_path, monkeypatch):
    from python_bridge import provenance as P
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())

    monkeypatch.setattr(P, "load_worker_identity",
                        lambda *a, **kw: {"nick": "other_worker", "worker_id": "x", "key": "00" * 32})
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.0})

    df = cat.all_runs()
    assert df.loc[df["run_id"] == run_id, "worker_nick"].iloc[0] == "other_worker"


def test_rebuild_index_preserves_worker_nick(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    doc = cat.get_document(run_id)
    expected_nick = doc["worker"]["nick"]

    cat.rebuild_index()

    df = cat.all_runs()
    assert df.loc[df["run_id"] == run_id, "worker_nick"].iloc[0] == expected_nick


def test_create_run_stores_vol_ratio_min_max(tmp_path):
    # task #62/#96 follow-up (2026-07-18): vol_ratio_min/max are real runs
    # columns now - a config that explicitly pins them (genuine static
    # mode) must be readable back, not silently dropped like they were
    # before this column existed.
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(vol_ratio_min=1.0, vol_ratio_max=1.0))
    df = cat.all_runs()
    row = df[df["run_id"] == run_id].iloc[0]
    assert row["vol_ratio_min"] == pytest.approx(1.0)
    assert row["vol_ratio_max"] == pytest.approx(1.0)


def test_create_run_defaults_vol_ratio_min_max_when_absent(tmp_path):
    # a config that never mentions vol_ratio_min/max (every card before
    # task #62/#96) stores SupervisorConfig's own true historical default
    # (0.5, 3.0), not NULL/None - matches store.py's INSERT fallback.
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    df = cat.all_runs()
    row = df[df["run_id"] == run_id].iloc[0]
    assert row["vol_ratio_min"] == pytest.approx(0.5)
    assert row["vol_ratio_max"] == pytest.approx(3.0)


def test_rebuild_index_preserves_vol_ratio_min_max(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(vol_ratio_min=1.0, vol_ratio_max=1.0))

    cat.rebuild_index()

    df = cat.all_runs()
    row = df[df["run_id"] == run_id].iloc[0]
    assert row["vol_ratio_min"] == pytest.approx(1.0)
    assert row["vol_ratio_max"] == pytest.approx(1.0)


def test_create_run_defaults_to_catalog_visibility(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    doc = cat.get_document(run_id)
    assert doc["visibility"] == "catalog"
    df = cat.all_runs()
    assert df.loc[df["run_id"] == run_id, "visibility"].iloc[0] == "catalog"


def test_create_run_personal_visibility(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(), visibility="personal")
    doc = cat.get_document(run_id)
    assert doc["visibility"] == "personal"


def test_set_visibility_promotes_without_renaming_file(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(), visibility="personal")
    files_before = set(os.listdir(tmp_path))

    cat.set_visibility(run_id, "catalog")

    assert doc_visibility(cat, run_id) == "catalog"
    assert set(os.listdir(tmp_path)) == files_before  # no rename
    df = cat.all_runs()
    assert df.loc[df["run_id"] == run_id, "visibility"].iloc[0] == "catalog"


def doc_visibility(cat, run_id):
    return cat.get_document(run_id)["visibility"]


def test_add_test_result_stores_deposit_and_ledger_sweep(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())

    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.1, "profit": 100.0},
                         deposit=1000000.0, ledger_sweep=True)

    doc = cat.get_document(run_id)
    tr = doc["test_runs"][0]
    assert tr["deposit"] == 1000000.0
    assert tr["ledger_sweep"] is True

    df = cat.all_test_runs()
    row = df[df["run_id"] == run_id].iloc[0]
    assert row["deposit"] == pytest.approx(1000000.0)
    assert row["ledger_sweep"] == 1


def test_add_test_result_stores_tick_cache_sha256(tmp_path):
    """Checklist item 8 (2026-07-13): the exact tick-data fingerprint a
    test_run was computed against must be preserved on the entry, so the
    master can later verify it against tick_cache.window_checksum()."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())

    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.1, "profit": 100.0},
                         tick_cache_sha256="deadbeef" * 8)

    doc = cat.get_document(run_id)
    assert doc["test_runs"][0]["tick_cache_sha256"] == "deadbeef" * 8


def test_add_test_result_omits_tick_cache_sha256_when_not_given(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())

    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.1, "profit": 100.0})

    doc = cat.get_document(run_id)
    assert "tick_cache_sha256" not in doc["test_runs"][0]


def test_add_test_result_stores_profit_factor_expected_payoff_z_score(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())

    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"profit_factor": 1.85, "expected_payoff": 11.9, "z_score": 0.42})

    df = cat.all_test_runs()
    row = df[df["run_id"] == run_id].iloc[0]
    assert row["profit_factor"] == pytest.approx(1.85)
    assert row["expected_payoff"] == pytest.approx(11.9)
    assert row["z_score"] == pytest.approx(0.42)


def test_rebuild_index_preserves_profit_factor_expected_payoff_z_score(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"profit_factor": 1.85, "expected_payoff": 11.9, "z_score": 0.42})

    cat.rebuild_index()

    df = cat.all_test_runs()
    row = df[df["run_id"] == run_id].iloc[0]
    assert row["profit_factor"] == pytest.approx(1.85)
    assert row["expected_payoff"] == pytest.approx(11.9)
    assert row["z_score"] == pytest.approx(0.42)


def test_add_test_result_omits_deposit_ledger_sweep_when_not_given(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, engine="mt5", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.1})
    doc = cat.get_document(run_id)
    tr = doc["test_runs"][0]
    assert "deposit" not in tr
    assert "ledger_sweep" not in tr


def test_rebuild_index_preserves_visibility_and_test_run_deposit(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(), visibility="personal")
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"recovery_factor": 1.1}, deposit=10000.0, ledger_sweep=False)

    n = cat.rebuild_index()
    assert n == 1
    df = cat.all_runs()
    assert df.loc[df["run_id"] == run_id, "visibility"].iloc[0] == "personal"
    tdf = cat.all_test_runs()
    trow = tdf[tdf["run_id"] == run_id].iloc[0]
    assert trow["deposit"] == pytest.approx(10000.0)
    assert trow["ledger_sweep"] == 0


def test_add_test_result_appends_multiple_periods(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())

    cat.add_test_result(run_id, engine="mt5", period=("2015-01-01", "2015-12-31"),
                         metrics={"recovery_factor": 1.1, "profit": 100.0})
    cat.add_test_result(run_id, engine="mt5", period=("2016-01-01", "2016-12-31"),
                         metrics={"recovery_factor": 1.4, "profit": 150.0})

    doc = cat.get_document(run_id)
    assert len(doc["test_runs"]) == 2
    assert doc["test_runs"][0]["period"] == ["2015-01-01", "2015-12-31"]
    assert doc["test_runs"][1]["period"] == ["2016-01-01", "2016-12-31"]

    df = cat.all_test_runs()
    assert len(df[df["run_id"] == run_id]) == 2


def test_find_by_param_hash_dedup(tmp_path):
    cat = RunCatalog(str(tmp_path))
    cfg = _config()
    run_id = cat.create_run("EURUSD", "BS", cfg)

    found = cat.find_by_param_hash(cfg)
    assert run_id in found

    different_cfg = _config(grid_step_base_pips_buy=99)
    assert cat.find_by_param_hash(different_cfg) == []


def test_param_hash_is_order_independent_but_value_sensitive():
    cfg = _config()
    h1 = param_hash(cfg)
    h2 = param_hash(dict(reversed(list(cfg.items()))))
    assert h1 == h2

    h3 = param_hash(_config(grid_step_base_pips_buy=99))
    assert h1 != h3


def test_param_hash_is_invariant_to_new_default_valued_fields():
    """2026-07-12 fix: TUNABLE_FIELDS has broken dedup on every past growth
    (~15 -> ~90 -> ~117) because the old param_hash() dumped every
    TUNABLE_FIELDS key present in the config dict - a document written
    before a field existed simply never had that key, so its hash was
    computed over a smaller set than a freshly-built config's full
    __dict__, even for "the same" touched parameters. Now only fields that
    DIFFER from the EA's own shipped default enter the hash, so adding a
    field with a sane default is a no-op for any config that never
    touched it."""
    import dataclasses

    from python_bridge.config import SupervisorConfig

    small = _config()  # only the handful of fields this test file has always used
    full = dataclasses.asdict(SupervisorConfig(symbol="EURUSD"))
    full.update(small)  # same touched values, every OTHER TUNABLE_FIELDS entry at its EA default
    assert param_hash(small) == param_hash(full)


def test_param_hash_still_distinguishes_a_default_valued_field_once_touched():
    import dataclasses

    from python_bridge.config import SupervisorConfig

    baseline = param_hash(dataclasses.asdict(SupervisorConfig(symbol="EURUSD")))
    touched = param_hash(dataclasses.asdict(
        SupervisorConfig(symbol="EURUSD", guard_close_all_by_drawdown_percent=40.0)))
    assert baseline != touched


def test_bulk_query_across_multiple_runs(tmp_path):
    cat = RunCatalog(str(tmp_path))
    r1 = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips=20))
    r2 = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips=40))
    cat.add_test_result(r1, "mt5", ("2025-01-01", "2025-06-01"), {"recovery_factor": 5.0})
    cat.add_test_result(r2, "mt5", ("2025-01-01", "2025-06-01"), {"recovery_factor": 1.0})

    df = cat.query(
        "SELECT r.run_id, t.recovery_factor FROM runs r JOIN test_runs t ON t.run_id = r.run_id "
        "WHERE t.recovery_factor > 2"
    )
    assert list(df["run_id"]) == [r1]


def test_rebuild_index_reconstructs_from_documents_alone(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "B", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.5})
    cat.set_scores(run_id, overall=2.5)
    cat.close()

    os.remove(os.path.join(tmp_path, "registry.sqlite3"))

    cat2 = RunCatalog(str(tmp_path))
    count = cat2.rebuild_index()
    assert count == 1

    df = cat2.all_runs()
    assert df.iloc[0]["run_id"] == run_id
    assert df.iloc[0]["overall_score"] == pytest.approx(2.5)
    assert len(cat2.all_test_runs()) == 1


def test_concurrent_writes_from_multiple_threads_dont_corrupt_or_error(tmp_path):
    """A mixed local+remote optuna campaign writes from two different
    scheduler threads at once (see optimize_supervisor_config_fast.py) -
    every run_id created must end up with exactly one matching test_runs
    row, and no thread should ever see a sqlite "database is locked" or
    cross-thread usage error."""
    cat = RunCatalog(str(tmp_path))
    errors = []

    def _worker(n):
        try:
            for i in range(20):
                run_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips=n * 100 + i))
                cat.add_test_result(run_id, "python", ("2025-01-01", "2025-02-01"), {"recovery_factor": float(i)})
        except Exception as e:  # noqa: BLE001 - test wants to see ANY failure
            errors.append(e)

    threads = [threading.Thread(target=_worker, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(cat.all_runs()) == 120
    assert len(cat.all_test_runs()) == 120
