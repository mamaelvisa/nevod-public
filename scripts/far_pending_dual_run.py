# -*- coding: utf-8 -*-
"""Thin CLI over python_bridge.far_pending_dual_run.compare_modes (TLAP
T12) - run one .set in several FarPendingOrdersDelete modes and print the
divergence report.

Usage:
    python -X utf8 scripts/far_pending_dual_run.py <path.set> SYMBOL FROM TO
        [--modes delete_none,delete_all_always] [--deposit 10000]
        [--all-modes] [--strict]
"""

# netprofit:ok - сравнивает два РЕЖИМА движка между собой на одной ленте - это сверка реализаций, а не экономик.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.far_pending_dual_run import (  # noqa: E402
    DEFAULT_MODE_PAIR, FAR_PENDING_MODES, compare_modes,
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("set_path")
    ap.add_argument("symbol")
    ap.add_argument("date_from", help="YYYY-MM-DD")
    ap.add_argument("date_to", help="YYYY-MM-DD")
    ap.add_argument("--modes", default=",".join(DEFAULT_MODE_PAIR),
                    help=f"comma-separated subset of {FAR_PENDING_MODES}")
    ap.add_argument("--all-modes", action="store_true", help="run all 4 modes")
    ap.add_argument("--deposit", type=float, default=10_000.0)
    ap.add_argument("--stop-out-level-percent", type=float, default=50.0)
    ap.add_argument("--account-leverage", type=int, default=500)
    ap.add_argument("--strict", action="store_true",
                    help="strict .set conversion (refuse unknown inputs)")
    args = ap.parse_args()

    modes = FAR_PENDING_MODES if args.all_modes else tuple(args.modes.split(","))
    result = compare_modes(
        args.set_path, args.symbol,
        datetime.strptime(args.date_from, "%Y-%m-%d"),
        datetime.strptime(args.date_to, "%Y-%m-%d"),
        modes=modes, deposit=args.deposit,
        stop_out_level_percent=args.stop_out_level_percent,
        account_leverage=args.account_leverage, strict=args.strict,
    )

    print(f"\n=== FarPendingOrdersDelete dual-run: {os.path.basename(args.set_path)} "
          f"({args.symbol} {args.date_from}..{args.date_to}) ===")
    for entry in result["per_mode"]:
        m = entry["metrics"]
        print(f"  {entry['mode']:32s} net_profit={m.get('net_profit')!s:>10} "
              f"trades={m.get('trades')!s:>5} equity_dd={m.get('equity_max_drawdown')!s:>9} "
              f"stopped_out_at={entry['stopped_out_at'] or '-'}")
    for mode, d in result["divergence"].items():
        verdict = "IDENTICAL" if d["identical"] else "DIVERGED"
        print(f"  vs {result['baseline_mode']}: {mode} -> {verdict} "
              f"(net_profit {d['net_profit_delta']:+}, trades {d['trades_delta']:+}, "
              f"equity_dd {d['equity_max_drawdown_delta']:+})")
    for w in result["warnings"]:
        if "VACUOUSLY" in str(w):
            print(f"  WARNING: {w}")
    print(json.dumps(result, ensure_ascii=False, default=str)[:2000], file=sys.stderr)


if __name__ == "__main__":
    main()
