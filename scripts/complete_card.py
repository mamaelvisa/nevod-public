# -*- coding: utf-8 -*-
"""Brings ONE card up to M1's draft standard format (ROADMAP.md §M, still
WIP) and, once complete, promotes it out of "personal" visibility into
the shared картотека - the automatic side of the Информер's "сделать
проходы завершенными и отправить в картотеку" button (one ticket per
run_id; the GUI enqueues one per pending personal card).

Runs whichever of the three standard passes (infinite balance / $10k no
piggy bank / $10k with piggy bank - python_bridge/catalog/
standard_format.py::missing_passes()) are still missing, via
scripts/run_fixed_pass.py's real engine call, then calls
RunCatalog.set_visibility(run_id, "catalog"). A card that's ALREADY
complete just gets promoted (no wasted compute).

Usage:
    python scripts/complete_card.py <run_id> [--catalog run_catalog/EURUSD_v5_fullcosts] [--symbol EURUSD]
"""
from __future__ import annotations

import argparse
import os
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, ROOT)
sys.path.insert(0, SCRIPTS_DIR)  # scripts/ is not a package - run_fixed_pass.py lives here

from python_bridge.catalog.standard_format import missing_passes, standard_flags  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from run_fixed_pass import run_fixed_pass  # noqa: E402


def complete_card(catalog: RunCatalog, run_id: str, symbol: str, host: str | None = None,
                   grace_period_days: int = 21) -> list[dict]:
    """Real work, importable by tests/the GUI without shelling out. Returns
    the list of passes that were actually run (empty if already complete).

    host: TEMPORARY (2026-07-13) - passed straight through to
    run_fixed_pass.py's own `host` param (see its docstring / ssh_jobs.py's
    KNOWN_WORKERS) to run the missing passes on a remote worker instead of
    locally. Catalog reads/writes stay local regardless.

    grace_period_days (2026-07-17): pass 0 when the symbol's ticks are a
    fixed CSV-imported window that MT5 itself cannot re-serve - the
    default 21 pushes fetch_date_to past the cached edge (the STATE.md
    findings-ledger grace x _clamp_future interaction, third real bite:
    this exact path broke all 12 CSV-imported pairs' standard passes in
    the 2026-07-17 wide pilot with copy_ticks_range failures, because no
    covering window can exist past the import boundary and the broker
    has no tick depth there to fetch)."""
    flags_df = standard_flags(catalog)
    row = flags_df.loc[flags_df["run_id"] == run_id]
    flags_row = row.iloc[0].to_dict() if not row.empty else {}

    todo = missing_passes(flags_row)
    for pass_spec in todo:
        run_fixed_pass(
            catalog, run_id, symbol,
            deposit=pass_spec["deposit"], ledger_sweep=pass_spec["ledger_sweep"],
            host=host, grace_period_days=grace_period_days,
        )
    catalog.set_visibility(run_id, "catalog")
    return todo


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_id")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog", "EURUSD_v5_fullcosts"))
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--host", default=None, help="run the missing passes on a remote worker, e.g. farmnode (TEMPORARY, see ssh_jobs.KNOWN_WORKERS)")
    args = ap.parse_args()

    catalog = RunCatalog(args.catalog)
    try:
        todo = complete_card(catalog, args.run_id, args.symbol, host=args.host)
    finally:
        catalog.close()

    if todo:
        print(f"{args.run_id}: ran {len(todo)} missing pass(es) - " +
              ", ".join(p["kind"] for p in todo))
    else:
        print(f"{args.run_id}: already complete")
    print(f"{args.run_id}: promoted to visibility=\"catalog\"")


if __name__ == "__main__":
    main()
