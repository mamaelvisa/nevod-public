# -*- coding: utf-8 -*-
"""Targeted black-sheep re-optimization (B4, python_bridge/black_sheep_reopt.py
::reoptimize_black_sheep()) over a PERSISTED basket (python_bridge/catalog/
baskets.py::BasketRegistry) - the "basket_reopt" manager ticket type's
subprocess target (python_bridge/manager/task_types.py). Saves the outcome
onto the basket document via BasketRegistry.save_reopt_result() - see
scripts/basket_analyze.py's own docstring for why the SCRIPT does this
(manager/daemon.py has no per-task-type completion hook, only a plain
exit-code->done/failed switch).

Mirrors scripts/reoptimize_black_sheep.py's own CLI closely (same
_config_from_document() filtering, same auto-detect-via-basket_leave_one_out
flow when no leg is named) - duplicated rather than imported, same as that
script's own _config_from_document is itself a documented duplicate of
build_basket_report.py's helper (scripts/ is not a package - see
complete_card.py's sys.path note). The one addition: --leg-run-id resolves
against the BASKET's own recorded legs (not a bare symbol), and the result
gets saved back onto the basket instead of just printed.

Usage:
    python scripts/basket_reopt.py <catalog_dir> <basket_id> --n-trials 30 \\
        [--leg-run-id <run_id>] [--date-from 2025-01-01] [--date-to 2025-07-01] \\
        [--deposit 10000] [--leverage 500]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.basket_builder import leg_factory_from_configs  # noqa: E402
from python_bridge.basket_seismo import basket_leave_one_out  # noqa: E402
from python_bridge.black_sheep_reopt import reoptimize_black_sheep  # noqa: E402
from python_bridge.catalog.baskets import BasketRegistry  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS  # noqa: E402

_FIELD_NAMES = {f.name for f in dataclasses.fields(SupervisorConfig)}


def _config_from_document(doc: dict) -> SupervisorConfig:
    """Same filtering as build_basket_report.py's own helper - doc["config"]
    is a TUNABLE_FIELDS-shaped dict, trimmed to SupervisorConfig's actual
    fields so an older/newer catalog schema doesn't TypeError the ctor."""
    cfg_dict = doc["config"]
    return SupervisorConfig(symbol=doc["symbol"],
                            **{k: v for k, v in cfg_dict.items() if k in _FIELD_NAMES})


def _default_window(docs: list[dict]) -> tuple[str, str] | None:
    """See scripts/basket_analyze.py's own copy of this helper - same
    "legs' shared latest test_runs period, or None if they disagree" rule."""
    periods = []
    for doc in docs:
        test_runs = doc.get("test_runs") or []
        if not test_runs:
            return None
        periods.append(tuple(test_runs[-1]["period"]))
    if len(set(periods)) == 1:
        return periods[0]
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("catalog_dir")
    ap.add_argument("basket_id")
    ap.add_argument("--n-trials", type=int, required=True)
    ap.add_argument("--leg-run-id", default=None,
                    help="run_id of the basket leg to target - skip A3 leave-one-out and "
                         "re-optimize this leg directly (must be one of the basket's own legs)")
    ap.add_argument("--tune", default=",".join(DEFAULT_ACTIVE_FIELDS),
                    help="comma-separated SupervisorConfig field names to sample on the "
                         "black-sheep leg (default: search_space.DEFAULT_ACTIVE_FIELDS)")
    ap.add_argument("--date-from", default=None,
                    help="YYYY-MM-DD (default: legs' shared latest test period)")
    ap.add_argument("--date-to", default=None)
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--leverage", type=int, default=500)
    ap.add_argument("--grace-period-days", type=int, default=21)
    ap.add_argument("--stop-out-level", type=float, default=50.0,
                    help="margin level %% - pass a negative value to disable the stop-out check")
    ap.add_argument("--require-cache", action="store_true", default=True,
                    help="fail loudly on a tick/bar cache miss instead of fetching from MT5 (default)")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    registry = BasketRegistry(args.catalog_dir)
    catalog = RunCatalog(args.catalog_dir)
    try:
        basket = registry.get_basket(args.basket_id)
        if basket is None:
            raise SystemExit(f"basket_reopt: unknown basket_id {args.basket_id!r} "
                             f"in {args.catalog_dir!r}")
        legs = basket["legs"]
        if len(legs) < 2:
            raise SystemExit(f"basket_reopt: basket {args.basket_id!r} has {len(legs)} leg(s) - "
                             f"needs at least 2 to hold one fixed while another is re-optimized")

        docs = {leg["run_id"]: catalog.get_document(leg["run_id"]) for leg in legs}
        configs: dict[str, SupervisorConfig] = {}
        for leg in legs:
            cfg = _config_from_document(docs[leg["run_id"]])
            configs[cfg.symbol] = cfg
        run_id_by_symbol = {leg["symbol"]: leg["run_id"] for leg in legs}
        symbol_by_run_id = {leg["run_id"]: leg["symbol"] for leg in legs}

        black_sheep_symbol = None
        if args.leg_run_id is not None:
            if args.leg_run_id not in symbol_by_run_id:
                raise SystemExit(
                    f"basket_reopt: --leg-run-id {args.leg_run_id!r} is not one of basket "
                    f"{args.basket_id!r}'s own legs ({sorted(symbol_by_run_id)})")
            black_sheep_symbol = symbol_by_run_id[args.leg_run_id]

        if args.date_from and args.date_to:
            date_from_s, date_to_s = args.date_from, args.date_to
        else:
            window = _default_window(list(docs.values()))
            if window is None:
                raise SystemExit(
                    "basket_reopt: could not derive a default date window (some leg has no "
                    "test_runs yet, or legs' latest test periods disagree) - pass --date-from/"
                    "--date-to explicitly")
            date_from_s, date_to_s = window
        date_from = datetime.fromisoformat(date_from_s)
        date_to = datetime.fromisoformat(date_to_s)
    finally:
        catalog.close()

    stop_out_level = args.stop_out_level if args.stop_out_level >= 0 else None
    basket_kwargs = dict(
        leverage=args.leverage, grace_period_days=args.grace_period_days,
        require_cache=args.require_cache,
    )

    if black_sheep_symbol is None:
        print(f"[basket_reopt] basket {args.basket_id!r}: {len(configs)} legs "
              f"({', '.join(sorted(configs))}) - running basket_leave_one_out() to find "
              f"the black sheep first", flush=True)
        factory = leg_factory_from_configs(configs, date_from, date_to, **basket_kwargs)
        loo = basket_leave_one_out(factory, deposit=args.deposit, stop_out_level_percent=stop_out_level)
        black_sheep_symbol = loo["black_sheep"]
        if black_sheep_symbol is None:
            raise SystemExit(
                "basket_reopt: basket_leave_one_out found no black sheep (no leg's removal "
                "improves the joint seismo score) - nothing to re-optimize; pass --leg-run-id "
                "explicitly to force a target anyway")
        print(f"[basket_reopt] black sheep: {black_sheep_symbol} "
              f"(full_seismo_score={loo['full_seismo_score']})", flush=True)

    leg_run_id = run_id_by_symbol[black_sheep_symbol]
    active_fields = tuple(f.strip() for f in args.tune.split(",") if f.strip())
    print(f"[basket_reopt] re-optimizing {black_sheep_symbol} (leg {leg_run_id}) over "
          f"{len(active_fields)} field(s), {args.n_trials} trial(s)", flush=True)

    out = reoptimize_black_sheep(
        configs, black_sheep_symbol, date_from, date_to, args.n_trials,
        active_fields=active_fields, deposit=args.deposit,
        stop_out_level_percent=stop_out_level, seed=args.seed, **basket_kwargs,
    )

    summary = {
        "black_sheep_symbol": out["black_sheep_symbol"],
        "n_trials": out["n_trials"],
        "n_completed": out["n_completed"],
        "n_pruned": out["n_pruned"],
        "baseline_joint_metrics": out["baseline"]["joint_metrics"],
        "baseline_joint_seismo_score": out["baseline"]["joint_seismo_score"],
        "best_joint_metrics": out["best"]["joint_metrics"] if out["best"] else None,
        "best_joint_seismo_score": out["best"]["joint_seismo_score"] if out["best"] else None,
        "best_black_sheep_config": out["best"]["black_sheep_config"] if out["best"] else None,
        "profitability_improved": out["profitability_improved"],
        "seismo_improved": out["seismo_improved"],
        "rescued": out["rescued"],
        "window": [date_from_s, date_to_s],
    }

    registry.save_reopt_result(args.basket_id, leg_run_id, summary)
    registry.close()

    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
