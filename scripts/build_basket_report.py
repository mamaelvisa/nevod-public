# -*- coding: utf-8 -*-
"""B1 (ROADMAP.md): proves the catalog-to-basket-run path end to end - pulls
SupervisorConfig objects for the given run_ids straight out of a RunCatalog
(one leg per run_id's symbol - two run_ids on the same symbol is a caller
error, not silently merged), builds PortfolioLeg objects via
python_bridge/basket_builder.py::build_legs_from_configs(), drives them
through engine.portfolio.run_portfolio(), and prints basic account-level
metrics. NOT a full HTML report like scripts/multicur_report.py (see that
script's docstring/build_legs() for the hand-curated 6-symbol precedent
this generalizes) - this is a thin CLI wire-up over the library functions,
proving the mechanism works, not a replacement for the production report.

Usage:
    python scripts/build_basket_report.py <run_id1> <run_id2> ... \\
        --date-from 2025-01-01 --date-to 2025-07-01 [--catalog run_catalog]
        [--deposit 10000] [--leverage 500] [--stop-out-level 50]
        [--ledger-sweep] [--grace-period-days 90]
"""
import argparse
import dataclasses
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.basket_builder import build_legs_from_configs  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.engine.portfolio import run_portfolio  # noqa: E402
from python_bridge.report import compute_metrics  # noqa: E402

_FIELD_NAMES = {f.name for f in dataclasses.fields(SupervisorConfig)}


def _config_from_document(doc: dict) -> SupervisorConfig:
    """doc["config"] is a TUNABLE_FIELDS-shaped dict (see catalog/store.py's
    schema docstring) - filtered to SupervisorConfig's actual fields the
    same way run_one_trial() does, so an older/newer catalog schema with
    extra or missing keys doesn't TypeError the constructor."""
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
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--leverage", type=int, default=500)
    ap.add_argument("--stop-out-level", type=float, default=50.0,
                    help="margin level %% - pass a negative value to disable the stop-out check")
    ap.add_argument("--ledger-sweep", action="store_true", help="piggy-bank mode")
    ap.add_argument("--grace-period-days", type=int, default=21)
    ap.add_argument("--require-cache", action="store_true", default=True,
                    help="fail loudly on a tick/bar cache miss instead of fetching from MT5 (default)")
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

    print(f"[build_basket_report] {len(configs)} legs: {', '.join(sorted(configs))}", flush=True)
    legs = build_legs_from_configs(
        configs, date_from, date_to, leverage=args.leverage,
        grace_period_days=args.grace_period_days, require_cache=args.require_cache,
    )

    stop_out_level = args.stop_out_level if args.stop_out_level >= 0 else None
    results = run_portfolio(legs, deposit=args.deposit,
                            stop_out_level_percent=stop_out_level,
                            ledger_sweep=args.ledger_sweep)

    all_cycles = [c for sc, lc in results for c in sc + lc]
    metrics = compute_metrics(all_cycles, reference_deposit=args.deposit)
    se0 = legs[0].short_engine

    summary = {
        "symbols": sorted(configs),
        "window": [args.date_from, args.date_to],
        "deposit": args.deposit,
        "leverage": args.leverage,
        "trades": metrics.get("trades"),
        "net_profit": metrics.get("net_profit"),
        "net_profit_liquidation": metrics.get("net_profit_liquidation"),
        # balance-based drawdown (closed cycles only) - this thin script
        # doesn't reconstruct the per-tick equity curve every leg would need
        # for the equity_max_drawdown figure multicur_report.py's full
        # report computes; see report.compute_metrics' own docstring for
        # the balance-vs-equity distinction.
        "balance_max_drawdown": metrics.get("max_drawdown"),
        "stopped_out_at": str(se0.stopped_out_at) if se0.stopped_out_at is not None else None,
        "min_margin_level_percent": se0.min_margin_level_percent,
        "ledger_withdrawn": se0.ledger_withdrawn if args.ledger_sweep else None,
        "ledger_active_balance": se0.ledger_active_balance if args.ledger_sweep else None,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
