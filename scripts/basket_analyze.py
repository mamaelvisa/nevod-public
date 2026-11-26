# -*- coding: utf-8 -*-
"""Runs basket_seismo.py::basket_leave_one_out() over a PERSISTED basket
(python_bridge/catalog/baskets.py::BasketRegistry) and saves the result onto
the basket document via BasketRegistry.save_analysis() - the "basket_analyze"
manager ticket type's subprocess target (python_bridge/manager/task_types.py).

Pulls SupervisorConfig objects for the basket's legs straight out of the
SAME RunCatalog the basket lives in (one leg per run_id's symbol, same
convention scripts/build_basket_report.py/reoptimize_black_sheep.py already
enforce - _config_from_document() below mirrors theirs), builds a leg
factory via basket_builder.py::leg_factory_from_configs() (B1), and drives
basket_seismo.py::basket_leave_one_out() (A3) exactly like scripts/
reoptimize_black_sheep.py's own CLI does when auto-detecting a black sheep -
this script exists because no existing script does JUST the leave-one-out
step without also running the (expensive, opt-in) re-optimization campaign.

Follows the established convention (scripts/complete_card.py: a queued
script writes its own result directly onto the catalog document) rather
than a daemon-side completion hook - manager/daemon.py's dispatch loop is a
plain exit-code->done/failed switch with NO per-task-type post-processing
of any kind (confirmed by reading build_argv()/_reap() there).

date_from/date_to default to the LATEST test_runs period shared by every
leg's own catalog document when not given explicitly (baskets themselves
carry no fixed window - see BasketRegistry's schema docstring) - raises a
clear error if the legs' latest periods disagree, asking for explicit
--date-from/--date-to instead of silently picking one leg's window.

Usage:
    python scripts/basket_analyze.py <catalog_dir> <basket_id> \\
        [--date-from 2025-01-01] [--date-to 2025-07-01] \\
        [--deposit 10000] [--leverage 500] [--grace-period-days 21]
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
from python_bridge.catalog.baskets import BasketRegistry  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.config import SupervisorConfig  # noqa: E402

_FIELD_NAMES = {f.name for f in dataclasses.fields(SupervisorConfig)}


def _config_from_document(doc: dict) -> SupervisorConfig:
    """Same filtering as build_basket_report.py's own helper - doc["config"]
    is a TUNABLE_FIELDS-shaped dict, trimmed to SupervisorConfig's actual
    fields so an older/newer catalog schema doesn't TypeError the ctor."""
    cfg_dict = doc["config"]
    return SupervisorConfig(symbol=doc["symbol"],
                            **{k: v for k, v in cfg_dict.items() if k in _FIELD_NAMES})


def _default_window(docs: list[dict]) -> tuple[str, str] | None:
    """(date_from, date_to) from the most recent test_runs period shared by
    EVERY leg document, or None if any leg has no test_runs yet, or the
    legs' latest periods disagree - see module docstring."""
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
    args = ap.parse_args()

    registry = BasketRegistry(args.catalog_dir)
    catalog = RunCatalog(args.catalog_dir)
    try:
        basket = registry.get_basket(args.basket_id)
        if basket is None:
            raise SystemExit(f"basket_analyze: unknown basket_id {args.basket_id!r} "
                             f"in {args.catalog_dir!r}")
        legs = basket["legs"]
        if len(legs) < 2:
            raise SystemExit(f"basket_analyze: basket {args.basket_id!r} has {len(legs)} leg(s) - "
                             f"leave-one-out needs at least 2")

        docs = {leg["run_id"]: catalog.get_document(leg["run_id"]) for leg in legs}
        configs: dict[str, SupervisorConfig] = {}
        for leg in legs:
            cfg = _config_from_document(docs[leg["run_id"]])
            configs[cfg.symbol] = cfg
        run_id_by_symbol = {leg["symbol"]: leg["run_id"] for leg in legs}

        if args.date_from and args.date_to:
            date_from_s, date_to_s = args.date_from, args.date_to
        else:
            window = _default_window(list(docs.values()))
            if window is None:
                raise SystemExit(
                    "basket_analyze: could not derive a default date window (some leg has no "
                    "test_runs yet, or legs' latest test periods disagree) - pass --date-from/"
                    "--date-to explicitly")
            date_from_s, date_to_s = window
        date_from = datetime.fromisoformat(date_from_s)
        date_to = datetime.fromisoformat(date_to_s)
    finally:
        catalog.close()

    stop_out_level = args.stop_out_level if args.stop_out_level >= 0 else None
    print(f"[basket_analyze] basket {args.basket_id!r}: {len(configs)} legs "
          f"({', '.join(sorted(configs))}), window {date_from_s}..{date_to_s}", flush=True)

    factory = leg_factory_from_configs(
        configs, date_from, date_to, leverage=args.leverage,
        grace_period_days=args.grace_period_days, require_cache=args.require_cache,
    )
    loo = basket_leave_one_out(factory, deposit=args.deposit, stop_out_level_percent=stop_out_level)

    analysis = {
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "window": [date_from_s, date_to_s],
        "full_seismo_score": loo["full_seismo_score"],
        "legs": [
            {
                "run_id": run_id_by_symbol[r["symbol"]],
                "symbol": r["symbol"],
                "seismo_score": r["seismo_score_without"],
                "improvement": r["improvement"],
                "harmful": r["symbol"] == loo["black_sheep"],
            }
            for r in loo["removals"]
        ],
        "worst_leg_run_id": run_id_by_symbol.get(loo["black_sheep"]) if loo["black_sheep"] else None,
        "dd_correlation": loo["dd_correlation"],
    }

    registry.save_analysis(args.basket_id, analysis)
    registry.close()

    print(json.dumps({
        "basket_id": args.basket_id,
        "full_seismo_score": analysis["full_seismo_score"],
        "worst_leg_run_id": analysis["worst_leg_run_id"],
        "black_sheep_symbol": loo["black_sheep"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
