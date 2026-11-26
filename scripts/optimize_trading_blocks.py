# -*- coding: utf-8 -*-
"""F1 (ROADMAP.md): thin CLI wire-up over python_bridge/trading_block_
optimizer.py::optimize_trading_blocks() - pulls SupervisorConfig objects
for the given run_ids straight out of a RunCatalog (same one-run_id-per-
symbol convention as scripts/reoptimize_black_sheep.py, whose
_config_from_document() this duplicates), then searches for a shared
no-trade SCHEDULE (weekly + intraday block-window fields) that maximizes
the basket's joint recovery_factor and prints the before/after verdict.
Not a catalog-writing campaign driver - this is a one-off "what schedule
would have helped this basket" investigation; the caller decides whether
to promote the winning schedule into the catalog by hand.

Usage:
    python scripts/optimize_trading_blocks.py <run_id1> <run_id2> ... \\
        --date-from 2025-01-01 --date-to 2025-07-01 --n-trials 30 \\
        [--apply-to EURUSD,XAUUSD] [--block-fields field1,field2,...] \\
        [--catalog run_catalog] [--deposit 10000] [--leverage 500]
        [--stop-out-level 50] [--ledger-sweep] [--grace-period-days 90]
"""
import argparse
import dataclasses
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.trading_block_optimizer import (  # noqa: E402
    DEFAULT_BLOCK_FIELDS,
    optimize_trading_blocks,
)

_FIELD_NAMES = {f.name for f in dataclasses.fields(SupervisorConfig)}


def _config_from_document(doc: dict) -> SupervisorConfig:
    """Same filtering as reoptimize_black_sheep.py's own helper - doc
    ["config"] is a TUNABLE_FIELDS-shaped dict, trimmed to SupervisorConfig's
    actual fields so an older/newer catalog schema doesn't TypeError the
    ctor."""
    cfg_dict = doc["config"]
    return SupervisorConfig(symbol=doc["symbol"],
                            **{k: v for k, v in cfg_dict.items() if k in _FIELD_NAMES})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_ids", nargs="+", help="RunCatalog run_ids - one leg per run_id's symbol")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--date-from", required=True, help="YYYY-MM-DD - judged window start")
    ap.add_argument("--date-to", required=True, help="YYYY-MM-DD - judged window end")
    ap.add_argument("--n-trials", type=int, required=True)
    ap.add_argument("--apply-to", default=None,
                    help="comma-separated symbols to search the shared schedule over "
                         "(default: every leg pulled from run_ids)")
    ap.add_argument("--block-fields", default=",".join(DEFAULT_BLOCK_FIELDS),
                    help="comma-separated SupervisorConfig field names to sample as the "
                         "no-trade schedule (default: trading_block_optimizer."
                         "DEFAULT_BLOCK_FIELDS - the weekly window + intraday_stop_trade slot 1)")
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--leverage", type=int, default=500)
    ap.add_argument("--stop-out-level", type=float, default=50.0,
                    help="margin level %% - pass a negative value to disable the stop-out check")
    ap.add_argument("--ledger-sweep", action="store_true", help="piggy-bank mode")
    ap.add_argument("--grace-period-days", type=int, default=21)
    ap.add_argument("--enable-costs", action="store_true", default=True)
    ap.add_argument("--require-cache", action="store_true", default=True,
                    help="fail loudly on a tick/bar cache miss instead of fetching from MT5 (default)")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    catalog = RunCatalog(args.catalog)
    try:
        configs: dict[str, SupervisorConfig] = {}
        for run_id in args.run_ids:
            doc = catalog.get_document(run_id)
            cfg = _config_from_document(doc)
            if cfg.symbol in configs:
                raise SystemExit(
                    f"run_ids {run_id!r} and an earlier one both map to symbol "
                    f"{cfg.symbol!r} - one leg per symbol only, pick a single run_id per symbol")
            configs[cfg.symbol] = cfg
    finally:
        catalog.close()

    date_from = datetime.fromisoformat(args.date_from)
    date_to = datetime.fromisoformat(args.date_to)
    stop_out_level = args.stop_out_level if args.stop_out_level >= 0 else None
    basket_kwargs = dict(
        leverage=args.leverage, grace_period_days=args.grace_period_days,
        enable_costs=args.enable_costs, require_cache=args.require_cache,
    )

    apply_to = None
    if args.apply_to:
        apply_to = {s.strip() for s in args.apply_to.split(",") if s.strip()}
    block_fields = tuple(f.strip() for f in args.block_fields.split(",") if f.strip())

    print(f"[optimize_trading_blocks] {len(configs)} legs: {', '.join(sorted(configs))} - "
          f"searching {len(block_fields)} block field(s) over "
          f"{sorted(apply_to) if apply_to else sorted(configs)}, {args.n_trials} trial(s)",
          flush=True)

    out = optimize_trading_blocks(
        configs, date_from, date_to, args.n_trials,
        block_fields=block_fields, apply_to=apply_to, deposit=args.deposit,
        stop_out_level_percent=stop_out_level, ledger_sweep=args.ledger_sweep,
        seed=args.seed, **basket_kwargs,
    )

    summary = {
        "apply_to": out["apply_to"],
        "n_trials": out["n_trials"],
        "n_completed": out["n_completed"],
        "n_pruned": out["n_pruned"],
        "baseline_windows": out["baseline"]["windows"],
        "baseline_joint_metrics": out["baseline"]["joint_metrics"],
        "best_schedule": out["best"]["schedule"] if out["best"] else None,
        "best_joint_metrics": out["best"]["joint_metrics"] if out["best"] else None,
        "improved": out["improved"],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
