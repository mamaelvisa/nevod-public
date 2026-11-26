import os

import pytest

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.baskets import BasketRegistry

_CONFIG = dict(
    grid_step_base_pips_buy=36, grid_step_base_pips_sell=36,
    take_proffit_base_pips_buy=19, take_proffit_base_pips_sell=19,
    multi_lots_factor_base_buy=1.6746, multi_lots_factor_base_sell=1.6746,
    mult_stop_base_buy=5, mult_stop_base_sell=5,
    max_lot_base_buy=9.68, max_lot_base_sell=9.68,
    adx_trend_threshold=21.89, adx_release_threshold=13.45,
)


def _seed_runs(tmp_path):
    """Two real run cards (different symbols) in one RunCatalog root - the
    minimal viable basket (leave-one-out needs >= 2 legs). Caller must
    close() the returned catalog."""
    catalog = RunCatalog(str(tmp_path))
    eur_id = catalog.create_run("EURUSD", "BS", _CONFIG)
    xau_id = catalog.create_run("XAUUSD", "B", _CONFIG)
    return catalog, eur_id, xau_id


def test_create_basket_writes_a_readable_document(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))

    bid = reg.create_basket("EUR+XAU burn-in", [eur_id, xau_id])
    doc = reg.get_basket(bid)

    assert doc["basket_id"] == bid
    assert doc["kind"] == "basket"
    assert doc["name"] == "EUR+XAU burn-in"
    assert doc["updated_at"] is None
    assert doc["last_analysis"] is None
    assert doc["reopt_history"] == []
    legs = {leg["run_id"]: leg for leg in doc["legs"]}
    assert legs[eur_id]["symbol"] == "EURUSD"
    assert legs[eur_id]["direction"] == "BS"
    assert legs[xau_id]["symbol"] == "XAUUSD"
    assert legs[xau_id]["direction"] == "B"
    catalog.close()


def test_created_document_is_sealed(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    bid = reg.create_basket("basket", [eur_id, xau_id])
    doc = reg.get_basket(bid)
    assert "checksum" in doc
    assert "worker" in doc
    assert "nick" in doc["worker"]
    catalog.close()


def test_filename_encodes_name(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    bid = reg.create_basket("my basket", [eur_id, xau_id])
    files = [f for f in os.listdir(tmp_path) if bid in f]
    assert len(files) == 1
    assert files[0].startswith("BSK_my_basket")
    catalog.close()


def test_create_basket_rejects_missing_run_id(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    with pytest.raises(ValueError, match="nonexistent-run-id"):
        reg.create_basket("bad basket", [eur_id, "nonexistent-run-id"])
    catalog.close()


def test_create_basket_reports_every_missing_run_id_at_once(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    with pytest.raises(ValueError) as excinfo:
        reg.create_basket("very bad basket", ["bad1", eur_id, "bad2"])
    assert "bad1" in str(excinfo.value)
    assert "bad2" in str(excinfo.value)
    catalog.close()


def test_create_basket_requires_at_least_one_run_id(tmp_path):
    reg = BasketRegistry(str(tmp_path))
    with pytest.raises(ValueError):
        reg.create_basket("empty", [])


def test_get_basket_returns_none_for_unknown_id(tmp_path):
    reg = BasketRegistry(str(tmp_path))
    assert reg.get_basket("nonexistent") is None


def test_list_baskets(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    b1 = reg.create_basket("basket one", [eur_id, xau_id])
    b2 = reg.create_basket("basket two", [eur_id, xau_id])

    baskets = reg.list_baskets()
    assert {b["basket_id"] for b in baskets} == {b1, b2}
    assert all(isinstance(b, dict) for b in baskets)
    catalog.close()


def test_list_baskets_empty(tmp_path):
    reg = BasketRegistry(str(tmp_path))
    assert reg.list_baskets() == []


def test_delete_basket(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    bid = reg.create_basket("to delete", [eur_id, xau_id])

    reg.delete_basket(bid)

    assert reg.get_basket(bid) is None
    assert reg.list_baskets() == []
    catalog.close()


def test_save_analysis_overwrites_last_analysis(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    bid = reg.create_basket("basket", [eur_id, xau_id])

    analysis1 = {"computed_at": "t1", "legs": [], "worst_leg_run_id": eur_id}
    reg.save_analysis(bid, analysis1)
    doc = reg.get_basket(bid)
    assert doc["last_analysis"] == analysis1
    assert doc["updated_at"] is not None

    analysis2 = {"computed_at": "t2", "legs": [], "worst_leg_run_id": xau_id}
    reg.save_analysis(bid, analysis2)
    doc = reg.get_basket(bid)
    assert doc["last_analysis"] == analysis2  # overwritten, not appended
    catalog.close()


def test_save_reopt_result_appends_to_history(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    bid = reg.create_basket("basket", [eur_id, xau_id])

    reg.save_reopt_result(bid, eur_id, {"rescued": True})
    reg.save_reopt_result(bid, xau_id, {"rescued": False})

    doc = reg.get_basket(bid)
    assert len(doc["reopt_history"]) == 2
    assert doc["reopt_history"][0]["leg_run_id"] == eur_id
    assert doc["reopt_history"][0]["result"] == {"rescued": True}
    assert doc["reopt_history"][1]["leg_run_id"] == xau_id
    assert doc["reopt_history"][1]["result"] == {"rescued": False}
    catalog.close()


def test_save_reopt_result_accepts_null_leg_run_id(tmp_path):
    """leg_run_id may be None - the caller let auto-detection pick the
    black sheep, still worth recording on the audit trail."""
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    bid = reg.create_basket("basket", [eur_id, xau_id])

    reg.save_reopt_result(bid, None, {"rescued": True})

    doc = reg.get_basket(bid)
    assert doc["reopt_history"][0]["leg_run_id"] is None
    catalog.close()


def test_rebuild_index_reconstructs_from_documents_alone(tmp_path):
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    bid = reg.create_basket("basket", [eur_id, xau_id])
    reg.save_analysis(bid, {"foo": "bar"})
    reg.close()
    catalog.close()

    os.remove(os.path.join(tmp_path, "registry.sqlite3"))

    catalog2 = RunCatalog(str(tmp_path))
    assert catalog2.rebuild_index() == 2

    reg2 = BasketRegistry(str(tmp_path))
    count = reg2.rebuild_index()
    assert count == 1

    doc = reg2.get_basket(bid)
    assert doc["last_analysis"] == {"foo": "bar"}
    catalog2.close()


def test_shares_registry_sqlite3_with_run_catalog(tmp_path):
    """Same root_dir/registry.sqlite3 as RunCatalog (store.py's "kind"
    discriminator) - creating a basket must not disturb the runs table."""
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    assert reg.db_path == catalog.db_path

    reg.create_basket("basket", [eur_id, xau_id])
    assert len(catalog.all_runs()) == 2
    assert len(reg.list_baskets()) == 1
    catalog.close()


def test_rebuild_index_on_a_shared_directory_does_not_crash_on_any_kind(tmp_path):
    """Same bug class test_scenarios.py/test_hypotheses.py already lock in
    from their own sides - a basket document sharing the directory must not
    make RunCatalog.rebuild_index() (or vice versa) choke on a foreign
    "kind"."""
    catalog, eur_id, xau_id = _seed_runs(tmp_path)
    reg = BasketRegistry(str(tmp_path))
    reg.create_basket("basket", [eur_id, xau_id])

    assert catalog.rebuild_index() == 2   # only the two run documents
    assert reg.rebuild_index() == 1       # only the basket document
    assert len(catalog.all_runs()) == 2
    assert len(reg.list_baskets()) == 1
    catalog.close()
