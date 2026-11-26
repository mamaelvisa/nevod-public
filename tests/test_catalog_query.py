import pytest

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.query import DEFAULT_COLUMNS, not_tested_row_to_ticket, query_catalog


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


def test_multi_symbol_multi_period_query_returns_matching_rows(tmp_path):
    """O2's own motivating example: EURUSD + AUDGBP 2022 as ONE query."""
    cat = RunCatalog(str(tmp_path))
    eur_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(eur_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 2.5})
    aud_id = cat.create_run("AUDGBP", "BS", _config(grid_step_base_pips_buy=40))
    cat.add_test_result(aud_id, "python", ("2022-03-01", "2022-09-01"), {"recovery_factor": 1.2})

    rows = query_catalog(cat, [
        {"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"},
        {"symbol": "AUDGBP", "date_from": "2022-01-01", "date_to": "2022-12-31"},
    ])

    assert len(rows) == 2
    by_symbol = {r["symbol"]: r for r in rows}
    assert by_symbol["EURUSD"]["run_id"] == eur_id
    assert by_symbol["EURUSD"]["status"] == "ok"
    assert by_symbol["EURUSD"]["recovery_factor"] == pytest.approx(2.5)
    assert by_symbol["AUDGBP"]["run_id"] == aud_id
    assert by_symbol["AUDGBP"]["status"] == "ok"


def test_query_mode_carries_real_mt5_compatible_flag(tmp_path):
    # task #62/#96 follow-up (2026-07-18): query-mode rows (_row_for_match)
    # get the same canonical compat verdict browse-mode rows do, not left
    # behind as a second, divergent gap.
    cat = RunCatalog(str(tmp_path))
    incompatible_id = cat.create_run("EURUSD", "BS", _config())  # adx_gate/vol_ratio at defaults
    cat.add_test_result(incompatible_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 2.5})
    static_id = cat.create_run(
        "AUDGBP", "BS",
        _config(use_adx_gate=False, use_probe=False, vol_ratio_min=1.0, vol_ratio_max=1.0),
    )
    cat.add_test_result(static_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 1.0})

    rows = query_catalog(cat, [
        {"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"},
        {"symbol": "AUDGBP", "date_from": "2022-01-01", "date_to": "2022-12-31"},
    ], columns=list(DEFAULT_COLUMNS) + ["mt5_compatible", "mt5_compat_reasons"])
    by_symbol = {r["symbol"]: r for r in rows}
    assert by_symbol["EURUSD"]["mt5_compatible"] is False
    assert by_symbol["AUDGBP"]["mt5_compatible"] is True
    assert by_symbol["AUDGBP"]["mt5_compat_reasons"] == ""


def test_absent_combination_returns_not_tested_placeholder(tmp_path):
    """O3: a queried (symbol, range) with no data renders as a
    "not tested" row instead of vanishing - and carries enough (symbol +
    requested period) to build a task from later."""
    cat = RunCatalog(str(tmp_path))
    eur_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(eur_id, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.0})

    rows = query_catalog(cat, [
        {"symbol": "XAUUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"},
    ])

    assert len(rows) == 1
    r = rows[0]
    assert r["status"] == "not_tested"
    assert r["symbol"] == "XAUUSD"
    assert r["period_start"] == "2022-01-01"
    assert r["period_end"] == "2022-12-31"
    assert r["run_id"] is None


def test_symbol_present_but_no_overlapping_period_is_not_tested(tmp_path):
    """The card exists and has test_runs, but none of them touch the
    requested window at all - still "not tested" for THIS request, not a
    silent match on an unrelated period."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2019-01-01", "2019-06-01"), {"recovery_factor": 2.0})

    rows = query_catalog(cat, [
        {"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"},
    ])

    assert len(rows) == 1
    assert rows[0]["status"] == "not_tested"


def test_partial_overlap_counts_as_a_match(tmp_path):
    """Overlap semantics (this module's design call, documented in
    query.py): a test_run only PARTIALLY covering the requested window
    still counts as tested data for it, unlike freshness.py's exact-period
    dedup match."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2022-06-01", "2023-06-01"), {"recovery_factor": 3.0})

    rows = query_catalog(cat, [
        {"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"},
    ])

    assert len(rows) == 1
    assert rows[0]["status"] == "ok"
    assert rows[0]["run_id"] == run_id


def test_best_overlapping_test_run_is_used_when_several_exist(tmp_path):
    """A card with two test_runs, only one of which substantially overlaps
    the requested window - the larger-overlap one wins as the
    representative row, not the first/last appended."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2022-01-01", "2022-01-05"), {"recovery_factor": 0.1})
    cat.add_test_result(run_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 5.0})

    rows = query_catalog(cat, [
        {"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"},
    ])

    assert len(rows) == 1
    assert rows[0]["recovery_factor"] == pytest.approx(5.0)


def test_default_columns_used_when_none_requested(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 2.0})

    rows = query_catalog(cat, [{"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"}])

    assert set(rows[0].keys()) == set(DEFAULT_COLUMNS)


def test_column_selection_restricts_and_extends_returned_fields(tmp_path):
    """columns can both narrow (a subset of the defaults) and widen (a
    config field not in DEFAULT_COLUMNS, e.g. grid_step_base_pips_buy)."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=55))
    cat.add_test_result(run_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 2.0})

    rows = query_catalog(
        cat,
        [{"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"}],
        columns=["symbol", "grid_step_base_pips_buy"],
    )

    assert rows == [{"symbol": "EURUSD", "grid_step_base_pips_buy": 55}]


def test_unknown_column_name_comes_back_as_none(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 2.0})

    rows = query_catalog(
        cat,
        [{"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"}],
        columns=["symbol", "totally_made_up_field"],
    )

    assert rows == [{"symbol": "EURUSD", "totally_made_up_field": None}]


def test_sort_by_ascending_and_descending(tmp_path):
    cat = RunCatalog(str(tmp_path))
    for symbol, rf in (("EURUSD", 3.0), ("AUDGBP", 1.0), ("XAUUSD", 2.0)):
        run_id = cat.create_run(symbol, "BS", _config(grid_step_base_pips_buy=30 + int(rf)))
        cat.add_test_result(run_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": rf})

    requests = [{"symbol": s, "date_from": "2022-01-01", "date_to": "2022-12-31"}
                for s in ("EURUSD", "AUDGBP", "XAUUSD")]

    ascending = query_catalog(cat, requests, sort_by="recovery_factor")
    assert [r["symbol"] for r in ascending] == ["AUDGBP", "XAUUSD", "EURUSD"]

    descending = query_catalog(cat, requests, sort_by="recovery_factor", descending=True)
    assert [r["symbol"] for r in descending] == ["EURUSD", "XAUUSD", "AUDGBP"]


def test_sort_puts_not_tested_none_values_after_real_ones(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 2.0})

    rows = query_catalog(
        cat,
        [
            {"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"},
            {"symbol": "GBPJPY", "date_from": "2022-01-01", "date_to": "2022-12-31"},
        ],
        sort_by="recovery_factor",
    )

    assert [r["status"] for r in rows] == ["ok", "not_tested"]


def test_multiple_matching_cards_for_one_request_all_returned(tmp_path):
    """"return the matching row(s)" - plural: more than one card of the
    same symbol overlapping the requested period all come back, not just
    the first found."""
    cat = RunCatalog(str(tmp_path))
    ids = []
    for i in range(2):
        run_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=30 + i))
        cat.add_test_result(run_id, "python", ("2022-01-01", "2022-12-31"), {"recovery_factor": 1.0 + i})
        ids.append(run_id)

    rows = query_catalog(cat, [{"symbol": "EURUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"}])

    assert {r["run_id"] for r in rows} == set(ids)


# --- O3: not_tested_row_to_ticket() ------------------------------------------

def test_not_tested_row_to_ticket_builds_fetch_and_campaign_pair():
    """The shared gap->task conversion, run against a hand-built not_tested
    row (query_catalog()'s own _not_tested_row() shape) - both O3's future
    GUI button and scripts/query_catalog.py's --enqueue-gaps call this same
    function, per ROADMAP's explicit ask."""
    row = {
        "symbol": "XAUUSD", "run_id": None, "status": "not_tested",
        "period_start": "2022-01-01", "period_end": "2022-12-31",
    }
    tickets = not_tested_row_to_ticket(row, catalog_dir="run_catalog/XAUUSD_v5")

    assert [t["type"] for t in tickets] == ["fetch_ticks", "campaign"]
    fetch, campaign = tickets

    assert fetch["args"] == {"symbol": "XAUUSD", "date_from": "2022-01-01", "date_to": "2022-12-31"}
    assert campaign["args"]["symbol"] == "XAUUSD"
    assert campaign["args"]["date_from"] == "2022-01-01"
    assert campaign["args"]["date_to"] == "2022-12-31"
    assert campaign["args"]["catalog_dir"] == "run_catalog/XAUUSD_v5"
    assert campaign["args"]["n_trials"] == 30  # default
    for t in tickets:
        assert t["priority"] == 0
        assert "XAUUSD" in t["note"] and "2022-01-01" in t["note"]


def test_not_tested_row_to_ticket_forwards_campaign_kwargs_and_overrides():
    row = {"symbol": "EURUSD", "status": "not_tested",
           "period_start": "2023-01-01", "period_end": "2023-06-01"}
    tickets = not_tested_row_to_ticket(
        row, catalog_dir="cat_dir", n_trials=100, priority=5, full_recipe=True, max_workers=4,
    )
    _, campaign = tickets
    assert campaign["args"]["n_trials"] == 100
    assert campaign["args"]["full_recipe"] is True
    assert campaign["args"]["max_workers"] == 4
    assert campaign["priority"] == 5 and tickets[0]["priority"] == 5


def test_not_tested_row_to_ticket_from_a_real_query_catalog_result(tmp_path):
    """End-to-end: query_catalog()'s own not_tested placeholder row (not a
    hand-built dict) feeds directly into not_tested_row_to_ticket() without
    any glue - this is the actual shape scripts/query_catalog.py's
    --enqueue-gaps iterates over."""
    cat = RunCatalog(str(tmp_path))
    rows = query_catalog(cat, [{"symbol": "GBPJPY", "date_from": "2024-01-01", "date_to": "2024-03-01"}])
    assert rows[0]["status"] == "not_tested"

    tickets = not_tested_row_to_ticket(rows[0], catalog_dir=str(tmp_path))
    assert tickets[0]["args"]["symbol"] == "GBPJPY"
    assert tickets[1]["args"]["date_from"] == "2024-01-01"
    assert tickets[1]["args"]["date_to"] == "2024-03-01"


def test_not_tested_row_to_ticket_rejects_an_ok_row():
    row = {"symbol": "EURUSD", "status": "ok", "period_start": "2022-01-01", "period_end": "2022-12-31"}
    with pytest.raises(ValueError, match="not_tested"):
        not_tested_row_to_ticket(row, catalog_dir="cat_dir")


def test_not_tested_row_to_ticket_rejects_a_row_missing_period():
    row = {"symbol": "EURUSD", "status": "not_tested", "period_start": None, "period_end": None}
    with pytest.raises(ValueError, match="missing"):
        not_tested_row_to_ticket(row, catalog_dir="cat_dir")
