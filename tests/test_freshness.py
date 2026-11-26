from datetime import datetime, timedelta, timezone

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.freshness import (
    DEFAULT_STALE_AFTER_DAYS,
    drift_check,
    extension_fingerprint,
    find_reusable_result,
    find_stale_run_ids,
    is_fresh,
    stale_cards_needing_tickets,
)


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


def test_fresh_card_not_flagged(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})
    stale = find_stale_run_ids(cat, now=datetime(2025, 6, 15, tzinfo=timezone.utc))
    assert stale == []


def test_old_card_flagged_past_threshold(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})
    now = datetime(2025, 6, 1, tzinfo=timezone.utc) + \
        timedelta(days=DEFAULT_STALE_AFTER_DAYS + 5)
    stale = find_stale_run_ids(cat, now=now)
    assert len(stale) == 1
    assert stale[0]["run_id"] == run_id
    assert stale[0]["symbol"] == "EURUSD"
    assert stale[0]["days_stale"] == DEFAULT_STALE_AFTER_DAYS + 5


def test_uses_latest_period_end_across_multiple_test_runs(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2024-01-01", "2024-06-01"),
                         {"recovery_factor": 1.0, "profit": 100.0, "trades": 10})
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})
    # "now" is fresh relative to the SECOND (later) period_end, stale relative
    # to the first - the function must use the max, not the first row it sees
    stale = find_stale_run_ids(cat, now=datetime(2025, 6, 15, tzinfo=timezone.utc))
    assert stale == []


def test_mt5_engine_staleness_is_independent_of_python(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})
    now = datetime(2025, 6, 15, tzinfo=timezone.utc)
    assert find_stale_run_ids(cat, engine="python", now=now) == []
    # no MT5 test_run exists at all for this run - not "stale" (that's D2's
    # unfinished-card territory), just absent from the mt5-engine result set
    assert find_stale_run_ids(cat, engine="mt5", now=now) == []


def test_card_with_no_test_runs_is_not_flagged_stale(tmp_path):
    cat = RunCatalog(str(tmp_path))
    cat.create_run("EURUSD", "BS", _config())  # never tested at all
    stale = find_stale_run_ids(
        cat, now=datetime(2030, 1, 1, tzinfo=timezone.utc))
    assert stale == []  # D2's job, not N1's


def test_extension_fingerprint_normalizes_trades_by_period_length():
    fp = extension_fingerprint(
        {"recovery_factor": 2.0, "trades": 60}, period_days=30)
    assert fp["recovery_factor"] == 2.0
    assert fp["trades_per_day"] == 2.0
    assert fp["seismo_score"] is None  # not supplied by the caller


def test_drift_check_within_tolerance():
    original = extension_fingerprint({"recovery_factor": 2.0, "trades": 60}, 30)
    extension = extension_fingerprint({"recovery_factor": 2.2, "trades": 20}, 10)
    result = drift_check(original, extension)
    assert result["within_tolerance"] is True
    assert result["fields"]["recovery_factor"]["within_tolerance"] is True
    assert result["fields"]["trades_per_day"]["within_tolerance"] is True
    assert "seismo_score" not in result["fields"]  # missing on both sides


def test_drift_check_flags_a_genuine_style_change():
    # recovery factor collapses and trade cadence quadruples - a real
    # behavioral change, not noise
    original = extension_fingerprint({"recovery_factor": 3.0, "trades": 30}, 30)
    extension = extension_fingerprint({"recovery_factor": 0.4, "trades": 120}, 30)
    result = drift_check(original, extension)
    assert result["within_tolerance"] is False
    assert result["fields"]["recovery_factor"]["within_tolerance"] is False
    assert result["fields"]["trades_per_day"]["within_tolerance"] is False


def test_drift_check_seismo_uses_absolute_tolerance():
    original = {"recovery_factor": None, "trades_per_day": None, "seismo_score": 10.0}
    close = {"recovery_factor": None, "trades_per_day": None, "seismo_score": 22.0}
    far = {"recovery_factor": None, "trades_per_day": None, "seismo_score": 40.0}
    assert drift_check(original, close)["fields"]["seismo_score"]["within_tolerance"] is True
    assert drift_check(original, far)["fields"]["seismo_score"]["within_tolerance"] is False


def test_drift_check_no_comparable_fields_returns_none_verdict():
    result = drift_check({}, {})
    assert result["fields"] == {}
    assert result["within_tolerance"] is None


# --- M4: red-ocean dedup -----------------------------------------------

def test_is_fresh_single_run_lookup(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})
    assert is_fresh(cat, run_id, now=datetime(2025, 6, 15, tzinfo=timezone.utc))
    stale_now = datetime(2025, 6, 1, tzinfo=timezone.utc) + timedelta(days=200)
    assert not is_fresh(cat, run_id, now=stale_now)


def test_is_fresh_false_when_no_test_run_for_that_engine(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    assert not is_fresh(cat, run_id, now=datetime(2025, 1, 1, tzinfo=timezone.utc))


def test_find_reusable_result_matches_same_config_and_period(tmp_path):
    # T-504: reuse needs the recorded input fingerprint to equal the requested one
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40,
                          "input_fp": "fp-a"})

    hit = find_reusable_result(cat, _config(), ("2025-01-01", "2025-06-01"),
                                now=datetime(2025, 6, 15, tzinfo=timezone.utc),
                                fingerprint="fp-a")
    assert hit is not None
    assert hit["recovery_factor"] == 2.5
    assert hit["source_run_id"] == run_id


def test_find_reusable_result_none_when_config_differs(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})

    different = _config(grid_step_base_pips_buy=99, grid_step_base_pips_sell=99)
    hit = find_reusable_result(cat, different, ("2025-01-01", "2025-06-01"),
                                now=datetime(2025, 6, 15, tzinfo=timezone.utc))
    assert hit is None


def test_find_reusable_result_none_when_period_differs(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})

    # same config, DIFFERENT window - not a duplicate, must recompute
    hit = find_reusable_result(cat, _config(), ("2024-01-01", "2024-06-01"),
                                now=datetime(2025, 6, 15, tzinfo=timezone.utc))
    assert hit is None


def test_find_reusable_result_none_when_match_is_stale(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})

    stale_now = datetime(2025, 6, 1, tzinfo=timezone.utc) + timedelta(days=200)
    hit = find_reusable_result(cat, _config(), ("2025-01-01", "2025-06-01"), now=stale_now)
    assert hit is None  # matches, but too old - a real trial must run


def test_find_reusable_result_reuses_a_blown_deposit_card_too(tmp_path):
    """M4's whole point: a stopped-out / net-negative card is EXACTLY as
    reusable as a winning one - it's negative-space data, not noise."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": -0.3, "profit": -8500.0, "trades": 210,
                          "input_fp": "fp-a"})

    hit = find_reusable_result(cat, _config(), ("2025-01-01", "2025-06-01"),
                                now=datetime(2025, 6, 15, tzinfo=timezone.utc),
                                fingerprint="fp-a")
    assert hit is not None
    assert hit["profit"] == -8500.0


def test_find_reusable_result_none_without_a_recorded_fingerprint(tmp_path):
    """T-504: a card written before the fingerprint is "unknown" - never reused."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.5, "profit": 1000.0, "trades": 40})
    hit = find_reusable_result(cat, _config(), ("2025-01-01", "2025-06-01"),
                                now=datetime(2025, 6, 15, tzinfo=timezone.utc),
                                fingerprint="fp-a")
    assert hit is None


def test_find_reusable_result_none_on_empty_catalog(tmp_path):
    cat = RunCatalog(str(tmp_path))
    hit = find_reusable_result(cat, _config(), ("2025-01-01", "2025-06-01"))
    assert hit is None


# --- N2: which stale cards need a new "extend" ticket -------------------

def test_stale_cards_needing_tickets_skips_already_queued(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id_a = cat.create_run("EURUSD", "BS", _config())
    run_id_b = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=40, grid_step_base_pips_sell=40))
    for rid in (run_id_a, run_id_b):
        cat.add_test_result(rid, "python", ("2025-01-01", "2025-06-01"),
                             {"recovery_factor": 2.0, "profit": 500.0, "trades": 30})

    stale_now = datetime(2025, 6, 1, tzinfo=timezone.utc) + timedelta(days=DEFAULT_STALE_AFTER_DAYS + 5)
    candidates = stale_cards_needing_tickets(cat, already_queued_run_ids=set(), now=stale_now)
    assert {c["run_id"] for c in candidates} == {run_id_a, run_id_b}

    # run_id_a already has a ticket pending from a prior scan - skip it
    candidates = stale_cards_needing_tickets(cat, already_queued_run_ids={run_id_a}, now=stale_now)
    assert {c["run_id"] for c in candidates} == {run_id_b}


def test_stale_cards_needing_tickets_respects_symbol_filter(tmp_path):
    cat = RunCatalog(str(tmp_path))
    eur = cat.create_run("EURUSD", "BS", _config())
    xau = cat.create_run("XAUUSD", "BS", _config())
    for rid in (eur, xau):
        cat.add_test_result(rid, "python", ("2025-01-01", "2025-06-01"),
                             {"recovery_factor": 2.0, "profit": 500.0, "trades": 30})

    stale_now = datetime(2025, 6, 1, tzinfo=timezone.utc) + timedelta(days=DEFAULT_STALE_AFTER_DAYS + 5)
    candidates = stale_cards_needing_tickets(cat, set(), symbol="XAUUSD", now=stale_now)
    assert {c["run_id"] for c in candidates} == {xau}


def test_stale_cards_needing_tickets_empty_when_nothing_stale(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"),
                         {"recovery_factor": 2.0, "profit": 500.0, "trades": 30})
    fresh_now = datetime(2025, 6, 15, tzinfo=timezone.utc)
    assert stale_cards_needing_tickets(cat, set(), now=fresh_now) == []
