import pytest

from python_bridge.catalog import RunCatalog
from python_bridge.sensitivity_analysis import binned_dependence, correlations, load_completed


def _config(**overrides):
    base = dict(
        grid_step_base_pips=20, take_proffit_base_pips=15, multi_lots_factor_base=1.5,
        mult_stop_base=6, max_lot_base=10.0, adx_trend_threshold=25.0, adx_release_threshold=20.0,
    )
    base.update(overrides)
    return base


def _seed_catalog(tmp_path, n=12):
    """grid_step_base_pips varies 10..21 and is constructed to correlate
    PERFECTLY with equity_dd (bigger grid_step -> deeper drawdown) and
    NEGATIVELY with profit - other fields stay constant, so only
    grid_step_base_pips should show up as correlated with anything."""
    cat = RunCatalog(str(tmp_path))
    for i in range(n):
        grid_step = 10 + i
        run_id = cat.create_run("EURUSD", "BS", _config(grid_step_base_pips=grid_step))
        cat.add_test_result(
            run_id, engine="python", period=("2025-01-01", "2025-06-01"),
            metrics={
                "profit": 1000.0 - grid_step * 10,
                "equity_dd": grid_step * 50.0,
                "recovery_factor": 2.0,
                "ulcer_index": grid_step * 0.1,
                "trades": 100,
            },
        )
    cat.close()
    return str(tmp_path)


def test_load_completed_drops_pruned_trials(tmp_path):
    cat = RunCatalog(str(tmp_path))
    run_id = cat.create_run("EURUSD", "BS", _config())
    cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                         metrics={"pruned_reason": "invalid config"})
    cat.close()

    df = load_completed(str(tmp_path))
    assert df.empty


def test_correlations_finds_the_varied_param(tmp_path):
    catalog_dir = _seed_catalog(tmp_path)
    df = load_completed(catalog_dir)
    corr = correlations(df)

    grid_vs_dd = corr[(corr["param"] == "grid_step_base_pips") & (corr["metric"] == "equity_dd")].iloc[0]
    assert grid_vs_dd["pearson"] == pytest.approx(1.0, abs=1e-6)

    grid_vs_profit = corr[(corr["param"] == "grid_step_base_pips") & (corr["metric"] == "profit")].iloc[0]
    assert grid_vs_profit["pearson"] == pytest.approx(-1.0, abs=1e-6)

    # every other tunable field was held constant across all seeded runs -
    # nunique() < 2 short-circuits them out of the correlation table entirely.
    assert set(corr["param"]) == {"grid_step_base_pips"}


def test_binned_dependence_orders_buckets_by_param(tmp_path):
    catalog_dir = _seed_catalog(tmp_path)
    df = load_completed(catalog_dir)
    table = binned_dependence(df, "grid_step_base_pips", "equity_dd", bins=4)

    assert not table.empty
    means = table["mean"].tolist()
    assert means == sorted(means)  # bigger grid_step bucket -> bigger mean equity_dd, monotonic by construction


def test_binned_dependence_empty_when_param_never_varied(tmp_path):
    cat = RunCatalog(str(tmp_path))
    for _ in range(5):
        run_id = cat.create_run("EURUSD", "BS", _config())
        cat.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                             metrics={"profit": 500.0, "equity_dd": 200.0})
    cat.close()

    df = load_completed(str(tmp_path))
    table = binned_dependence(df, "grid_step_base_pips", "equity_dd")
    assert table.empty
