# -*- coding: utf-8 -*-
"""U1/U3/U5 - thin CLI over python_bridge/catalog/scenarios.py::ScenarioRegistry.
No logic of its own - every verb is a direct call into the library so a
scenario built here is identical to one built programmatically (same schema,
same JSON document). See scenarios.py's module docstring for the full field
list and the U1 schema.

Usage:
  python scripts/scenario.py <catalog_root> create --title "..." --symbol XAUUSD
      --date-from 2025-01-01 --date-to 2025-08-30
      [--description "..."] [--hypothesis-id abc123]
      [--timeframe H1] [--direction both] [--n-trials 200] [--seed 42]
      [--use-probe] [--deposit 10000] [--margin-safety-fraction 0.5]
      [--grace-period-days 90]
      [--active-fields grid_step_base_pips_buy,grid_step_base_pips_sell]
      [--baseline-overrides '{"max_lot_base_buy": 5.0}']
      [--recipe '{"enable_swap": true, "enable_commission": true}']

  python scripts/scenario.py <catalog_root> show <scenario_id>

  python scripts/scenario.py <catalog_root> list [--symbol XAUUSD] [--hypothesis-id abc123]

  python scripts/scenario.py <catalog_root> update <scenario_id>
      [--title "..."] [--description "..."] [--n-trials 400]
      [--active-fields ...] [--baseline-overrides '{...}'] [--recipe '{...}']
      (any other scenario field also accepted by name, e.g. --symbol/--seed/
      --date-from/--date-to/--deposit/--direction/--timeframe/--use-probe)
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.catalog.scenarios import ScenarioRegistry  # noqa: E402


def _csv_fields(raw: str) -> list[str]:
    return [f.strip() for f in raw.split(",") if f.strip()]


def _print_doc(doc: dict) -> None:
    print(json.dumps(doc, indent=2, ensure_ascii=False))


def _cmd_create(reg: ScenarioRegistry, args: argparse.Namespace) -> None:
    scenario_id = reg.create_scenario(
        title=args.title,
        symbol=args.symbol,
        date_from=args.date_from,
        date_to=args.date_to,
        description=args.description,
        hypothesis_id=args.hypothesis_id,
        timeframe=args.timeframe,
        direction=args.direction,
        n_trials=args.n_trials,
        seed=args.seed,
        use_probe=args.use_probe,
        deposit=args.deposit,
        margin_safety_fraction=args.margin_safety_fraction,
        grace_period_days=args.grace_period_days,
        active_fields=_csv_fields(args.active_fields) if args.active_fields else None,
        baseline_overrides=json.loads(args.baseline_overrides) if args.baseline_overrides else None,
        recipe=json.loads(args.recipe) if args.recipe else None,
    )
    print(f"created scenario {scenario_id}")
    _print_doc(reg.get_document(scenario_id))


def _cmd_show(reg: ScenarioRegistry, args: argparse.Namespace) -> None:
    _print_doc(reg.get_document(args.scenario_id))


def _cmd_list(reg: ScenarioRegistry, args: argparse.Namespace) -> None:
    if args.symbol:
        df = reg.query_by_symbol(args.symbol)
    elif args.hypothesis_id:
        df = reg.query_by_hypothesis(args.hypothesis_id)
    else:
        df = reg.all_scenarios()

    if df.empty:
        print("(no scenarios)")
        return
    for _, row in df.iterrows():
        print(f"{row['scenario_id']}  {row['symbol']:<10} {row['title']}"
              f"{'  hypothesis=' + row['hypothesis_id'] if row['hypothesis_id'] else ''}")


def _cmd_update(reg: ScenarioRegistry, args: argparse.Namespace) -> None:
    fields = {}
    if args.title is not None:
        fields["title"] = args.title
    if args.description is not None:
        fields["description"] = args.description
    if args.symbol is not None:
        fields["symbol"] = args.symbol
    if args.timeframe is not None:
        fields["timeframe"] = args.timeframe
    if args.date_from is not None:
        fields["date_from"] = args.date_from
    if args.date_to is not None:
        fields["date_to"] = args.date_to
    if args.direction is not None:
        fields["direction"] = args.direction
    if args.n_trials is not None:
        fields["n_trials"] = args.n_trials
    if args.seed is not None:
        fields["seed"] = args.seed
    if args.deposit is not None:
        fields["deposit"] = args.deposit
    if args.hypothesis_id is not None:
        fields["hypothesis_id"] = args.hypothesis_id
    if args.active_fields is not None:
        fields["active_fields"] = _csv_fields(args.active_fields)
    if args.baseline_overrides is not None:
        fields["baseline_overrides"] = json.loads(args.baseline_overrides)
    if args.recipe is not None:
        fields["recipe"] = json.loads(args.recipe)

    if not fields:
        print("nothing to update - pass at least one field", file=sys.stderr)
        sys.exit(1)

    reg.update_scenario(args.scenario_id, **fields)
    _print_doc(reg.get_document(args.scenario_id))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("catalog_root")
    sub = ap.add_subparsers(dest="verb", required=True)

    p_create = sub.add_parser("create", help="create a new scenario")
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--symbol", required=True)
    p_create.add_argument("--date-from", required=True)
    p_create.add_argument("--date-to", required=True)
    p_create.add_argument("--description", default="")
    p_create.add_argument("--hypothesis-id", default=None)
    p_create.add_argument("--timeframe", default="H1")
    p_create.add_argument("--direction", default="both", choices=["both", "buy", "sell"])
    p_create.add_argument("--n-trials", type=int, default=200)
    p_create.add_argument("--seed", type=int, default=42)
    p_create.add_argument("--use-probe", action="store_true")
    p_create.add_argument("--deposit", type=float, default=10000.0)
    p_create.add_argument("--margin-safety-fraction", type=float, default=0.5)
    p_create.add_argument("--grace-period-days", type=int, default=21)
    p_create.add_argument("--active-fields", help="comma-separated field names (default: search_space.DEFAULT_ACTIVE_FIELDS)")
    p_create.add_argument("--baseline-overrides", help="JSON object, TUNABLE_FIELDS -> value")
    p_create.add_argument("--recipe", help="JSON object, partial override of DEFAULT_RECIPE")
    p_create.set_defaults(func=_cmd_create)

    p_show = sub.add_parser("show", help="print one scenario's full document")
    p_show.add_argument("scenario_id")
    p_show.set_defaults(func=_cmd_show)

    p_list = sub.add_parser("list", help="list scenarios")
    p_list.add_argument("--symbol", default=None)
    p_list.add_argument("--hypothesis-id", default=None)
    p_list.set_defaults(func=_cmd_list)

    p_update = sub.add_parser("update", help="hand-edit an existing scenario")
    p_update.add_argument("scenario_id")
    p_update.add_argument("--title", default=None)
    p_update.add_argument("--description", default=None)
    p_update.add_argument("--symbol", default=None)
    p_update.add_argument("--timeframe", default=None)
    p_update.add_argument("--date-from", default=None)
    p_update.add_argument("--date-to", default=None)
    p_update.add_argument("--direction", default=None, choices=[None, "both", "buy", "sell"])
    p_update.add_argument("--n-trials", type=int, default=None)
    p_update.add_argument("--seed", type=int, default=None)
    p_update.add_argument("--deposit", type=float, default=None)
    p_update.add_argument("--hypothesis-id", default=None)
    p_update.add_argument("--active-fields", default=None, help="comma-separated field names")
    p_update.add_argument("--baseline-overrides", default=None, help="JSON object")
    p_update.add_argument("--recipe", default=None, help="JSON object, partial override")
    p_update.set_defaults(func=_cmd_update)

    args = ap.parse_args()
    reg = ScenarioRegistry(args.catalog_root)
    try:
        args.func(reg, args)
    finally:
        reg.close()


if __name__ == "__main__":
    main()
