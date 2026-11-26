# -*- coding: utf-8 -*-
"""O1/O2/O3/G1 - thin CLI over python_bridge/catalog/query.py::query_catalog().
G1 parity requirement: the O-series catalog browser (GUI, out of scope
here) and this CLI call the SAME library function, so a query that can be
built in the browser can also be scripted/checked from a terminal or a
CI job - this script has no query logic of its own.

Usage: python scripts/query_catalog.py <catalog_root>
    --symbol EURUSD:2022-01-01:2022-12-31
    --symbol AUDGBP:2022-01-01:2022-12-31
    [--columns symbol,run_id,recovery_factor,status]
    [--sort-by recovery_factor] [--descending]
    [--enqueue-gaps [--n-trials 30] [--priority 0] [--queue-dir DIR] [--dry-run]]

Each repeated --symbol is one request (SYMBOL:DATE_FROM:DATE_TO, ISO
dates) - O2's "EURUSD + AUDGBP 2022" example is two --symbol flags in one
invocation, not two separate script runs. A (symbol, range) combination
with no matching data prints as status=not_tested (O3) instead of being
silently omitted.

--enqueue-gaps (O3's CLI/CP parity requirement) turns EVERY status=
not_tested row in the result into a queued fetch_ticks+campaign ticket
pair, via query.py::not_tested_row_to_ticket() - the SAME gap->task
conversion function a future GUI's row-action button would call, per
ROADMAP.md's explicit "one shared function, not two implementations" ask.
Requires --columns to include symbol/period_start/period_end/status (true
of the default column set already).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.catalog.query import DEFAULT_COLUMNS, not_tested_row_to_ticket, query_catalog  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.manager.queue_store import QueueStore  # noqa: E402


def _parse_symbol_arg(raw: str) -> dict:
    parts = raw.split(":")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError(
            f"--symbol expects SYMBOL:DATE_FROM:DATE_TO, got {raw!r}")
    symbol, date_from, date_to = parts
    return {"symbol": symbol, "date_from": date_from, "date_to": date_to}


def _format_table(rows: list[dict], columns: list[str]) -> str:
    if not rows:
        return "(no rows)"
    widths = {c: max(len(c), *(len(str(r.get(c))) for r in rows)) for c in columns}
    header = "  ".join(c.ljust(widths[c]) for c in columns)
    sep = "  ".join("-" * widths[c] for c in columns)
    lines = [header, sep]
    for r in rows:
        lines.append("  ".join(str(r.get(c)).ljust(widths[c]) for c in columns))
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("catalog_root")
    ap.add_argument("--symbol", action="append", dest="symbols", required=True,
                     type=_parse_symbol_arg, metavar="SYMBOL:DATE_FROM:DATE_TO",
                     help="repeatable - one request per flag, e.g. "
                          "--symbol EURUSD:2022-01-01:2022-12-31")
    ap.add_argument("--columns", default=",".join(DEFAULT_COLUMNS),
                     help="comma-separated column names (default: %(default)s)")
    ap.add_argument("--sort-by", help="column name to sort rows by")
    ap.add_argument("--descending", action="store_true",
                     help="sort descending (default: ascending)")
    ap.add_argument("--enqueue-gaps", action="store_true",
                     help="O3: enqueue a fetch_ticks+campaign ticket pair for every "
                          "status=not_tested row in the result")
    ap.add_argument("--n-trials", type=int, default=30,
                     help="campaign ticket's n_trials (only used with --enqueue-gaps)")
    ap.add_argument("--priority", type=int, default=0,
                     help="ticket priority (only used with --enqueue-gaps)")
    ap.add_argument("--queue-dir", default=None,
                     help="QueueStore directory (default: run_catalog/_queue, only used "
                          "with --enqueue-gaps)")
    ap.add_argument("--dry-run", action="store_true",
                     help="with --enqueue-gaps, print tickets instead of enqueueing them")
    # T-027: --enqueue-gaps writes campaign tickets STRAIGHT into the queue
    # (QueueStore.add), bypassing the manager CLI where the T41 gate used to
    # live - a whole catalog of gaps could be enqueued for a symbol the
    # screening had already condemned. The gate is the shared one; only the
    # flags are local.
    from scripts.launch_guard import add_gate_flags
    add_gate_flags(ap)
    args = ap.parse_args()

    columns = [c.strip() for c in args.columns.split(",") if c.strip()]

    catalog = RunCatalog(args.catalog_root)
    rows = query_catalog(catalog, args.symbols, columns=columns,
                          sort_by=args.sort_by, descending=args.descending)
    catalog.close()

    not_tested = sum(1 for r in rows if r.get("status") == "not_tested")
    print(f"{len(rows)} row(s) ({not_tested} not_tested)\n")
    print(_format_table(rows, columns))

    if args.enqueue_gaps:
        from scripts.launch_guard import LaunchRefused, guard
        queue = QueueStore(args.queue_dir) if args.queue_dir else QueueStore()
        enqueued = 0
        seen: dict = {}
        print()
        for row in rows:
            if row.get("status") != "not_tested":
                continue
            tickets = not_tested_row_to_ticket(
                row, catalog_dir=args.catalog_root, n_trials=args.n_trials,
                priority=args.priority)
            if not tickets:
                continue
            # The gate judges the SYMBOL, so one verdict covers every gap row
            # of that symbol - asked once, remembered (screening a condemned
            # symbol per row would be both slow and shouty). The refusal
            # drops the WHOLE pair: downloading ticks for a symbol that will
            # never get a campaign is the same wasted night, one tier down.
            symbol = str(row.get("symbol")
                         or (tickets[0].get("args") or {}).get("symbol")
                         or "").upper()
            if symbol not in seen:
                try:
                    guard(symbol, skip_screen=args.skip_screen,
                          max_age_days=args.screen_max_age_days,
                          context="query_catalog --enqueue-gaps")
                    seen[symbol] = True
                except LaunchRefused:
                    seen[symbol] = False
            if not seen[symbol]:
                continue
            for ticket in tickets:
                verb = "would enqueue" if args.dry_run else "enqueue"
                print(f"{verb} {ticket['type']}: {ticket['args']}")
                if not args.dry_run:
                    queue.add(**ticket)
                    enqueued += 1
        print(f"\n{enqueued} ticket(s) {'would be ' if args.dry_run else ''}enqueued for gaps")
        blocked = sorted(s for s, ok in seen.items() if not ok)
        if blocked:
            print(f"ворота Т41 отклонили символы: {', '.join(blocked)} "
                  f"(обход: --skip-screen \"причина\")")
            # non-zero so a wrapper cannot read "0 tickets" as "no gaps"
            from scripts.launch_guard import GATE_EXIT_CODE
            return GATE_EXIT_CODE
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
