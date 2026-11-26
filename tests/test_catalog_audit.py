import pytest

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.audit import find_unfinished_cards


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


def test_never_tested_card_is_flagged(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())

    candidates = find_unfinished_cards(cat)

    assert len(candidates) == 1
    c = candidates[0]
    assert c["run_id"] == run_id
    assert c["symbol"] == "EURUSD"
    assert c["reason"] == "never_tested"
    assert c["longest_period_days"] is None
    assert c["peer_count"] == 0


def test_fully_tested_card_alone_in_catalog_is_not_flagged(tmp_path):
    """A single tested card has no peers to be judged "short" against -
    only the never-tested case is unconditional; short-window needs
    comparability data that doesn't exist yet with just one card."""
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.0})

    candidates = find_unfinished_cards(cat)

    assert candidates == []


def test_short_window_flagged_relative_to_peers(tmp_path):
    """Three cards of the same symbol tested over ~150 days, one tested
    over only 10 days - the short one should be flagged as short_window,
    the long ones should not be flagged at all."""
    cat = RunCatalog(str(tmp_path))
    long_ids = []
    for i in range(3):
        rid = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=30 + i))
        cat.add_test_result(rid, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.0})
        long_ids.append(rid)

    short_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=99))
    cat.add_test_result(short_id, "python", ("2025-01-01", "2025-01-11"), {"recovery_factor": 0.5})

    candidates = find_unfinished_cards(cat)

    assert len(candidates) == 1
    c = candidates[0]
    assert c["run_id"] == short_id
    assert c["reason"] == "short_window"
    assert c["longest_period_days"] == pytest.approx(10)
    assert c["peer_median_days"] == pytest.approx(151)
    assert c["peer_count"] == 3


def test_short_window_not_flagged_without_enough_peers(tmp_path):
    """Same shape as the previous test but with only ONE long-window peer
    (below the default min_peers=2) - too thin a sample to call the short
    card "shorter than peers", so nothing gets flagged."""
    cat = RunCatalog(str(tmp_path))
    long_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(long_id, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.0})

    short_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=99))
    cat.add_test_result(short_id, "python", ("2025-01-01", "2025-01-11"), {"recovery_factor": 0.5})

    candidates = find_unfinished_cards(cat)

    assert candidates == []


def test_short_window_not_flagged_when_all_cards_are_similar_length(tmp_path):
    """Relative comparison, not an absolute date range: every card in this
    catalog uses a short (30-day) window, so none of them is "short
    relative to peers" - this must NOT flag anything just because 30 days
    is shorter than some hardcoded "full recipe" window."""
    cat = RunCatalog(str(tmp_path))
    for i in range(4):
        rid = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=30 + i))
        cat.add_test_result(rid, "python", ("2025-01-01", "2025-01-31"), {"recovery_factor": 1.0})

    assert find_unfinished_cards(cat) == []


def test_card_credited_for_its_longest_test_run(tmp_path):
    """A card with a short probe run AND a full run alongside it should be
    judged by its LONGEST test_runs period, not penalized for also
    carrying the short one."""
    cat = RunCatalog(str(tmp_path))
    for i in range(2):
        rid = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=30 + i))
        cat.add_test_result(rid, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.0})

    mixed_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=50))
    cat.add_test_result(mixed_id, "python", ("2025-01-01", "2025-01-05"), {"recovery_factor": 0.1})
    cat.add_test_result(mixed_id, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.1})

    assert find_unfinished_cards(cat) == []


def test_different_symbols_compared_independently(tmp_path):
    """A short EURUSD window must not be judged against XAUUSD peers -
    peer comparison is per-symbol."""
    cat = RunCatalog(str(tmp_path))
    for i in range(3):
        rid = cat.create_run("XAUUSD", "BS", _config(grid_step_base_pips_buy=30 + i))
        cat.add_test_result(rid, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.0})

    eurusd_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=99))
    cat.add_test_result(eurusd_id, "python", ("2025-01-01", "2025-01-11"), {"recovery_factor": 0.5})

    # EURUSD has no peers of its own -> not flagged, even though it's
    # short compared to the (irrelevant) XAUUSD cards.
    assert find_unfinished_cards(cat) == []


def test_config_summary_has_key_fields_not_full_dump(tmp_path):
    cat = RunCatalog(str(tmp_path))
    cat.create_run("EURUSD", "BS", _config())

    c = find_unfinished_cards(cat)[0]

    assert c["config_summary"]["grid_step_base_pips_buy"] == 36
    assert c["config_summary"]["adx_trend_threshold"] == pytest.approx(21.89)
    # use_probe is stored on the doc's config but is not an identity
    # summary field - the summary is deliberately a few key fields, not
    # the whole ~180-field TUNABLE_FIELDS dump.
    assert "use_probe" not in c["config_summary"]


def test_short_window_ratio_and_min_peers_are_configurable(tmp_path):
    cat = RunCatalog(str(tmp_path))
    for i in range(2):
        rid = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=30 + i))
        cat.add_test_result(rid, "python", ("2025-01-01", "2025-06-01"), {"recovery_factor": 2.0})

    # a card at 80% of peer median: default ratio (0.5) does not flag it,
    # a looser ratio (0.9) does.
    partial_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips_buy=99))
    cat.add_test_result(partial_id, "python", ("2025-01-01", "2025-04-25"), {"recovery_factor": 1.0})

    assert find_unfinished_cards(cat) == []
    flagged = find_unfinished_cards(cat, short_window_ratio=0.9)
    assert len(flagged) == 1
    assert flagged[0]["run_id"] == partial_id

    # raising min_peers above the available peer count (2) suppresses the
    # flag even with the looser ratio.
    assert find_unfinished_cards(cat, short_window_ratio=0.9, min_peers=3) == []


def test_results_sorted_by_symbol_then_run_id(tmp_path):
    cat = RunCatalog(str(tmp_path))
    cat.create_run("XAUUSD", "BS", _config())
    cat.create_run("EURUSD", "BS", _config())

    candidates = find_unfinished_cards(cat)

    symbols = [c["symbol"] for c in candidates]
    assert symbols == sorted(symbols)
