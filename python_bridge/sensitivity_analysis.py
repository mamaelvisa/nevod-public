"""Correlates tunable supervisor-config parameters against stability
metrics across a RunCatalog - task #4 from the 2026-07-07 task list: "which
knobs make a config more fragile (deeper equity drawdown, worse ulcer
index) without necessarily buying more profit". The catalog's SQL columns
already had everything needed for this (see catalog/store.py) - nothing
had ever actually correlated them until now.

Read-only over an existing catalog directory - safe to run alongside a
still-writing live campaign (SQLite handles concurrent readers fine; a
partial/in-progress campaign just means fewer rows to correlate against
so far).

No sklearn/scipy dependency (not part of this project's stack): Pearson/
Spearman correlation via pandas' own .corr(), and a quantile-binned
mean-per-bucket table as a dependency-light stand-in for a real partial-
dependence plot - honest about how little data backs each point, rather
than a fitted curve that would overfit the handful of trials most
campaigns will have completed so far.

Usage:
    python -m python_bridge.sensitivity_analysis run_catalog/EURUSD_stopout_v3_riskfix
"""

from __future__ import annotations

import argparse

import pandas as pd

from .catalog import RunCatalog

# Only the TUNABLE_FIELDS (see config.py) actually indexed as their own SQL
# columns in catalog/store.py's runs table - probe_level_threshold/
# probe_cut_multiplier aren't, and parsing every JSON document just for two
# rarely-searched fields isn't worth it for a first pass.
INDEXED_PARAM_FIELDS = (
    "grid_step_base_pips", "take_proffit_base_pips", "multi_lots_factor_base",
    "mult_stop_base", "max_lot_base", "adx_trend_threshold", "adx_release_threshold",
)

STABILITY_METRICS = ("equity_dd", "recovery_factor", "ulcer_index")
PROFIT_METRIC = "profit"


def load_completed(catalog_dir: str) -> pd.DataFrame:
    """One row per (run, test_run) - pruned/errored trials never got a
    test_runs row at all (see optimize_supervisor_config_fast.py's
    _on_complete), so the join alone already excludes them; the explicit
    dropna guards a trial that WAS run but produced no real trades (metrics
    all None) from still sneaking in as spurious zero/None noise."""
    catalog = RunCatalog(catalog_dir)
    try:
        df = catalog.query(
            "SELECT r.*, t.profit, t.equity_dd, t.recovery_factor, t.ulcer_index, "
            "t.martin_ratio, t.trades "
            "FROM runs r JOIN test_runs t ON t.run_id = r.run_id"
        )
    finally:
        catalog.close()
    return df.dropna(subset=["profit"])


def correlations(df: pd.DataFrame) -> pd.DataFrame:
    """Pearson (linear) and Spearman (monotonic, robust to outliers - this
    project's own recovery_factor/martin_ratio distributions are extremely
    heavy-tailed, see the 2026-07-06/07 sessions) correlation of each
    varied tunable parameter against profit and each stability metric."""
    rows = []
    for param in INDEXED_PARAM_FIELDS:
        if df[param].nunique(dropna=True) < 2:
            continue  # campaign never actually varied this field - nothing to correlate
        for metric in (PROFIT_METRIC, *STABILITY_METRICS):
            sub = df[[param, metric]].dropna()
            if len(sub) < 3 or sub[metric].nunique() < 2:
                continue  # a constant metric (e.g. every seeded trial's recovery_factor tied)
                # has no defined correlation - skip rather than emit a NaN row
            rows.append({
                "param": param,
                "metric": metric,
                "n": len(sub),
                "pearson": round(float(sub[param].corr(sub[metric])), 3),
                "spearman": round(float(sub[param].corr(sub[metric], method="spearman")), 3),
            })
    return pd.DataFrame(rows)


def binned_dependence(df: pd.DataFrame, param: str, metric: str, bins: int = 4) -> pd.DataFrame:
    """Quantile-binned mean(metric) per param bucket."""
    sub = df[[param, metric]].dropna()
    distinct = sub[param].nunique()
    if len(sub) < 2 or distinct < 2:
        return pd.DataFrame()
    sub = sub.copy()
    sub["bucket"] = pd.qcut(sub[param], q=min(bins, distinct), duplicates="drop")
    return sub.groupby("bucket", observed=True)[metric].agg(["mean", "count"]).reset_index()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog_dir")
    parser.add_argument("--bins", type=int, default=4)
    parser.add_argument("--dependence-metric", default="equity_dd", choices=(PROFIT_METRIC, *STABILITY_METRICS))
    args = parser.parse_args()

    df = load_completed(args.catalog_dir)
    if df.empty:
        print("no completed (non-pruned) test_runs in this catalog yet")
        return

    print(f"{len(df)} completed test_runs\n")

    corr = correlations(df)
    if corr.empty:
        print("not enough variation/data yet to correlate anything")
    else:
        print("=== correlations (tunable param vs metric) ===")
        print(corr.sort_values(["metric", "param"]).to_string(index=False))

    print(f"\n=== quantile-binned dependence ({args.dependence_metric}) ===")
    for param in INDEXED_PARAM_FIELDS:
        table = binned_dependence(df, param, args.dependence_metric, bins=args.bins)
        if table.empty:
            continue
        print(f"\n-- {param} vs {args.dependence_metric} --")
        print(table.to_string(index=False))


if __name__ == "__main__":
    main()
