# -*- coding: utf-8 -*-
"""N2 (ROADMAP.md §N) - scans a catalog for stale cards (catalog/freshness.py's
find_stale_run_ids: latest python test_run older than --stale-after-days)
and enqueues an "extend" ticket (python_bridge/manager/task_types.py) for
each one that doesn't already have one queued - the task manager (А1)
then picks these up like any other ticket, priority-ordered alongside
campaigns/verifications. Low priority by default (0, LAB_MANUAL.md's
manager default) - freshness upkeep is background work, not something
that should preempt an active campaign.

TIME-triggered and automatic, distinct from D2's manual "unfinished,
please complete" audit (that one needs a human to mark candidates).

Usage:
    python scripts/enqueue_stale_extensions.py <catalog_dir>
        [--stale-after-days 90] [--symbol EURUSD] [--priority 0] [--dry-run]
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog.freshness import DEFAULT_STALE_AFTER_DAYS, stale_cards_needing_tickets  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.manager.queue_store import QueueStore  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("catalog_dir")
    ap.add_argument("--stale-after-days", type=int, default=DEFAULT_STALE_AFTER_DAYS)
    ap.add_argument("--symbol", help="restrict to one symbol (default: every symbol in the catalog)")
    ap.add_argument("--priority", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="print what would be enqueued, queue nothing")
    args = ap.parse_args()

    catalog = RunCatalog(args.catalog_dir)
    queue = QueueStore()
    # already_queued: any run_id with an "extend" ticket in ANY state (not
    # just "queued") - a card that's already running, or even done/failed
    # from a recent scan, shouldn't get a second ticket piled on immediately;
    # a failed extension gets manually requeued (queue_store's own
    # requeue_failed), not silently re-enqueued fresh by the next scan.
    already_queued = {t.args.get("run_id") for t in queue.list() if t.type == "extend"}

    candidates = stale_cards_needing_tickets(
        catalog, already_queued, stale_after_days=args.stale_after_days, symbol=args.symbol)

    for card in candidates:
        print(f"{'would enqueue' if args.dry_run else 'enqueue'} {card['run_id']} "
              f"({card['symbol']}, {card['days_stale']}d stale)")
        if not args.dry_run:
            queue.add(
                "extend",
                {"run_id": card["run_id"], "catalog_dir": args.catalog_dir, "symbol": card["symbol"]},
                priority=args.priority,
                note=f"N2 auto-extension: {card['days_stale']}d stale as of scan time",
            )

    print(f"\n{len(candidates)} ticket(s) {'would be ' if args.dry_run else ''}enqueued")
    catalog.close()


if __name__ == "__main__":
    main()
