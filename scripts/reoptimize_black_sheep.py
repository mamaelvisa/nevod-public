# -*- coding: utf-8 -*-
"""B4 (ROADMAP.md): thin CLI wire-up over python_bridge/black_sheep_reopt.py
::reoptimize_black_sheep() - pulls SupervisorConfig objects for the given
run_ids straight out of a RunCatalog (same one-run_id-per-symbol convention
as scripts/build_basket_report.py, whose _config_from_document() this
mirrors), auto-detects the black sheep via basket_seismo.py::
basket_leave_one_out() (A3) when --black-sheep-symbol isn't given, then
runs the targeted re-optimization campaign (B4) and prints the before/after
verdict. Not a catalog-writing campaign driver like optimize_supervisor_
config_fast.py - this is a small, one-off "does rescuing this leg actually
work" investigation; the caller decides whether to promote the best trial's
config into the catalog by hand.

Usage:
    python scripts/reoptimize_black_sheep.py <run_id1> <run_id2> ... \\
        --date-from 2025-01-01 --date-to 2025-07-01 --n-trials 30 \\
        [--black-sheep-symbol EURUSD] [--tune field1,field2,...] \\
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

from python_bridge.basket_builder import leg_factory_from_configs  # noqa: E402
from python_bridge.basket_seismo import basket_leave_one_out  # noqa: E402
from python_bridge.black_sheep_reopt import reoptimize_black_sheep  # noqa: E402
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_ids", nargs="+", help="RunCatalog run_ids - one leg per run_id's symbol")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--date-from", required=True, help="YYYY-MM-DD - judged window start")
    ap.add_argument("--date-to", required=True, help="YYYY-MM-DD - judged window end")
    ap.add_argument("--n-trials", type=int, required=True)
    ap.add_argument("--black-sheep-symbol", default=None,
                    help="skip A3 leave-one-out and re-optimize this symbol directly")
    ap.add_argument("--tune", default=",".join(DEFAULT_ACTIVE_FIELDS),
                    help="comma-separated SupervisorConfig field names to sample on the "
                         "black-sheep leg (default: search_space.DEFAULT_ACTIVE_FIELDS)")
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

    black_sheep_symbol = args.black_sheep_symbol
    if black_sheep_symbol is None:
        print(f"[reoptimize_black_sheep] {len(configs)} legs: {', '.join(sorted(configs))} - "
              f"running basket_leave_one_out() to find the black sheep first", flush=True)
        factory = leg_factory_from_configs(configs, date_from, date_to, **basket_kwargs)
        loo = basket_leave_one_out(factory, deposit=args.deposit,
                                   stop_out_level_percent=stop_out_level)
        black_sheep_symbol = loo["black_sheep"]
        if black_sheep_symbol is None:
            raise SystemExit(
                "basket_leave_one_out found no black sheep (no leg's removal improves the "
                "joint seismo score) - nothing to re-optimize; pass --black-sheep-symbol "
                "explicitly to force a target anyway")
        print(f"[reoptimize_black_sheep] black sheep: {black_sheep_symbol} "
              f"(full_seismo_score={loo['full_seismo_score']}, "
              f"removal improvement={next(r['improvement'] for r in loo['removals'] if r['symbol'] == black_sheep_symbol)})",
              flush=True)

    active_fields = tuple(f.strip() for f in args.tune.split(",") if f.strip())
    print(f"[reoptimize_black_sheep] re-optimizing {black_sheep_symbol} over "
          f"{len(active_fields)} field(s), {args.n_trials} trial(s)", flush=True)

    out = reoptimize_black_sheep(
        configs, black_sheep_symbol, date_from, date_to, args.n_trials,
        active_fields=active_fields, deposit=args.deposit,
        stop_out_level_percent=stop_out_level, ledger_sweep=args.ledger_sweep,
        seed=args.seed, **basket_kwargs,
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
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
