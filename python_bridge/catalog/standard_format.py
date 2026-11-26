# -*- coding: utf-8 -*-
"""M1's draft standard-format completion check (ROADMAP.md §M, still WIP -
the three-run baseline below is the current draft, not a final spec) plus
a separate MT5-verified signal.

Three PYTHON-engine passes make a card "complete" for the purposes of
this check (confirmed with the user 2026-07-12: MT5 verification is a
separate, manual, per-user action - see catalog/store.py's test_runs
"engine"="mt5" entries - and deliberately NOT part of completeness here):
1. An "infinite"-balance pass (deposit >= INFINITE_BALANCE_THRESHOLD).
2. A $10,000 pass WITHOUT the piggy bank (ledger_sweep off).
3. A $10,000 pass WITH the piggy bank (ledger_sweep on).

has_mt5_verified is reported alongside these three but is NOT required
for is_standard_complete() - it answers a different question ("has
anyone actually re-run this in real MT5"), tracked because the GUI wants
it as its own filterable column (ROADMAP.md W).
"""

from __future__ import annotations

import pandas as pd

STANDARD_DEPOSIT = 10000.0
INFINITE_BALANCE_THRESHOLD = 500000.0

_FLAGS_SQL = """
    SELECT run_id,
      MAX(CASE WHEN engine='python' AND deposit >= ? THEN 1 ELSE 0 END) AS has_infinite_balance,
      MAX(CASE WHEN engine='python' AND (deposit IS NULL OR deposit = ?)
               AND COALESCE(ledger_sweep, 0) = 0 THEN 1 ELSE 0 END) AS has_no_piggy_bank,
      MAX(CASE WHEN engine='python' AND deposit = ? AND ledger_sweep = 1 THEN 1 ELSE 0 END) AS has_piggy_bank,
      MAX(CASE WHEN engine='mt5' THEN 1 ELSE 0 END) AS has_mt5_verified
    FROM test_runs
    GROUP BY run_id
"""


def standard_flags(catalog) -> pd.DataFrame:
    """Per-run_id booleans (0/1), one indexed SQL aggregate over the whole
    test_runs table - same "cheap SQL over the summary table, not a
    per-doc JSON scan" principle gui/server.py::catalog_stats()'s
    red_ocean_approx already uses. Deposit/ledger_sweep are absent
    (NULL) on every test_run predating this feature and on
    pruned/failed/reused campaign entries (store.py's add_test_result
    note) - has_no_piggy_bank treats a NULL deposit as "the $10k/no-piggy
    default" since that IS what run_one_trial()'s own defaults were
    before this feature existed, so old cards aren't penalized."""
    return catalog.query(
        _FLAGS_SQL,
        (INFINITE_BALANCE_THRESHOLD, STANDARD_DEPOSIT, STANDARD_DEPOSIT),
    )


def is_standard_complete(flags_row: dict) -> bool:
    """True once all three M1 python-engine passes are present. Does NOT
    require has_mt5_verified (module docstring)."""
    return bool(
        flags_row.get("has_infinite_balance")
        and flags_row.get("has_no_piggy_bank")
        and flags_row.get("has_piggy_bank")
    )


def missing_passes(flags_row: dict) -> list[dict]:
    """The (deposit, ledger_sweep) pairs still needed to reach
    is_standard_complete() - scripts/complete_card.py's real to-do list
    for one card, not just a bool."""
    out = []
    if not flags_row.get("has_infinite_balance"):
        out.append({"deposit": INFINITE_BALANCE_THRESHOLD * 2, "ledger_sweep": False, "kind": "infinite_balance"})
    if not flags_row.get("has_no_piggy_bank"):
        out.append({"deposit": STANDARD_DEPOSIT, "ledger_sweep": False, "kind": "no_piggy_bank"})
    if not flags_row.get("has_piggy_bank"):
        out.append({"deposit": STANDARD_DEPOSIT, "ledger_sweep": True, "kind": "piggy_bank"})
    return out
