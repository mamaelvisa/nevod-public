# -*- coding: utf-8 -*-
"""D2 - "unfinished cards" audit (ROADMAP.md D2, personal/core half only).

Scans a RunCatalog for cards that were created but never actually tested,
or tested over a window much shorter than peer cards of the same symbol -
candidates for a human to review and decide whether to finish testing them
(ROADMAP.md scenario #7). Does NOT rank candidates by "interestingness"
(open design question, see ROADMAP.md) - just lists objective candidates
matching the criteria implemented in
python_bridge/catalog/audit.py::find_unfinished_cards().

Usage: python scripts/audit_unfinished.py <catalog_root> [--symbol EURUSD]
    [--short-window-ratio 0.5] [--min-peers 2]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.catalog.audit import (  # noqa: E402
    DEFAULT_MIN_PEERS,
    DEFAULT_SHORT_WINDOW_RATIO,
    find_unfinished_cards,
)
from python_bridge.catalog.store import RunCatalog  # noqa: E402


def _fmt_config(summary: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in summary.items()) or "(no summary fields present)"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("catalog_root")
    ap.add_argument("--symbol", help="only report candidates for this symbol")
    ap.add_argument("--short-window-ratio", type=float, default=DEFAULT_SHORT_WINDOW_RATIO,
                     help="flag a tested card if its longest test_runs period is below this "
                          "fraction of the same-symbol peer median (default %(default)s)")
    ap.add_argument("--min-peers", type=int, default=DEFAULT_MIN_PEERS,
                     help="minimum other tested same-symbol cards needed before a short "
                          "window is judged 'short relative to peers' (default %(default)s)")
    args = ap.parse_args()

    catalog = RunCatalog(args.catalog_root)
    candidates = find_unfinished_cards(
        catalog, short_window_ratio=args.short_window_ratio, min_peers=args.min_peers)
    if args.symbol:
        candidates = [c for c in candidates if c["symbol"] == args.symbol]

    never_tested = [c for c in candidates if c["reason"] == "never_tested"]
    short_window = [c for c in candidates if c["reason"] == "short_window"]

    print(f"{len(candidates)} unfinished candidate(s) "
          f"({len(never_tested)} never tested, {len(short_window)} short window)\n")

    for c in candidates:
        print(f"{c['run_id']}  {c['symbol']:<8} {c['direction'] or '?':<3} reason={c['reason']}")
        print(f"    config: {_fmt_config(c['config_summary'])}")
        if c["reason"] == "short_window":
            print(f"    longest test_runs period: {c['longest_period_days']:.0f} days "
                  f"vs. catalog median {c['peer_median_days']:.0f} days for {c['symbol']} "
                  f"({c['peer_count']} peer(s))")
        print()

    catalog.close()


if __name__ == "__main__":
    main()
