# -*- coding: utf-8 -*-
"""O1/O2 - ergonomic catalog query/sort/filter (ROADMAP.md O section,
"Catalog browser"): store.py's `RunCatalog.query()` is a raw-SQL escape
hatch - fine for a one-off bulk-analysis script, but the "modern database
browser" UX the user asked for (O1 toggleable columns, O2 multi-symbol/
multi-range filter in ONE request, O3 a missing combination renders as
"не тестировалось" instead of vanishing) needs a caller-facing shape that
doesn't require hand-writing SQL per query. This module is that shape; the
GUI (later, out of scope here) and scripts/query_catalog.py (this repo's
CLI/CP parity requirement, G1) both call query_catalog() below - one
implementation, not two.

Request shape: {"symbol": "EURUSD", "date_from": "2022-01-01",
"date_to": "2022-12-31"} - the exact shape ROADMAP.md's own example uses,
kept as an explicit dict (not freshness.py's `period: tuple[str, str]`
positional pair) because a query REQUEST is built from CLI flags/GUI form
fields one at a time, where named keys are more legible than a positional
tuple; internally this module still folds date_from/date_to into a
(start, end) pair the same way freshness.py does, for the same
overlap-style date-interval math.

Matching semantics (a design call - not fully specified upstream): a
request MATCHES a card if the card's symbol is an exact match AND at
least one of its test_runs OVERLAPS the requested [date_from, date_to]
window (any shared day, not full containment either direction). Overlap,
not exact equality: freshness.py::find_reusable_result() already uses
EXACT period-string equality for ITS question ("is this the identical
experiment already done" - M4 dedup, where a near-miss period is
correctly treated as a different experiment). That's the right rule for
dedup but the wrong rule for browsing - O2's own motivating example
("EURUSD + AUDGBP 2022") means "was this symbol tested SOMEWHERE inside
2022", not "tested over EXACTLY 2022-01-01..2022-12-31". When a card has
more than one test_run overlapping the same request, the one with the
LARGEST overlap (most days shared with the requested window) is used as
that card's representative row - the request is "what do we know about
EURUSD in 2022", one answer per matching card, not one row per test_run.

A request with NO matching card at all does not vanish (O3's own
complaint about naive filtering) - it comes back as ONE placeholder row
with status="not_tested", carrying the symbol/date_from/date_to the
caller asked for (P3/O3's "turn this gap directly into a tester task"
needs exactly that much to build the task, nothing more is invented
here - task creation itself is out of scope, same boundary
stale_cards_needing_tickets() draws in freshness.py for N2).
"""

from __future__ import annotations

from datetime import date

from .store import RunCatalog

# Default columns when the caller doesn't pick any - a compact identity +
# headline-metrics summary (created_at, the worker who sealed the card,
# symbol/direction, the period actually matched, the handful of metrics
# any card is likely to have), not the full ~180-field TUNABLE_FIELDS
# config dump nor the full test_run payload (cycles/warnings/
# walk_forward) - same restraint as audit.py::_config_summary(). A caller
# that wants a config field as a column can still ask for one by name
# (see _row_for_match below - every config key is available, just not
# in this default set).
DEFAULT_COLUMNS = (
    "symbol", "run_id", "created_at", "user", "direction",
    "period_start", "period_end", "engine",
    "recovery_factor", "profit", "equity_dd", "trades", "sharpe_ratio",
    "status",
)

# A test_run entry's metrics carry report.py's canonical names OR the
# plain ad-hoc ones a caller passed directly to add_test_result() - same
# fallback chain as store.py::_sql_summary_fields(), repeated here rather
# than imported because that helper returns a fixed positional tuple (SQL
# column order), not a name-addressable lookup, which is what a
# caller-chosen columns list needs.
_METRIC_ALIASES = {
    "recovery_factor": ("equity_recovery_factor", "recovery_factor"),
    "profit": ("net_profit", "profit"),
    "equity_dd": ("equity_max_drawdown", "equity_dd", "max_drawdown"),
    "trades": ("trades",),
    "sharpe_ratio": ("sharpe_ratio",),
    "ulcer_index": ("equity_ulcer_index", "balance_ulcer_index", "ulcer_index"),
    "martin_ratio": ("equity_martin_ratio", "balance_martin_ratio", "martin_ratio"),
}


def _metric(metrics: dict, name: str):
    for key in _METRIC_ALIASES.get(name, (name,)):
        value = metrics.get(key)
        if value is not None:
            return value
    return None


def _parse_date(s: str) -> date:
    return date.fromisoformat(str(s)[:10])


def _overlap_days(a_start: date, a_end: date, b_start: date, b_end: date):
    """Overlap (in days) between two closed date intervals, or None if
    they don't share a single day. 0 is a valid overlap (single shared
    day) and must NOT be confused with "no overlap" by callers - that's
    why this returns None rather than a negative number for "no overlap"."""
    lo, hi = max(a_start, b_start), min(a_end, b_end)
    return (hi - lo).days if lo <= hi else None


def _best_matching_test_run(test_runs: list[dict], date_from: date, date_to: date):
    """Picks the test_run with the LARGEST overlap against the requested
    window (module docstring: one representative row per matching card,
    not one per test_run). Returns None if nothing overlaps at all -
    unparseable/missing period entries are skipped, not treated as a
    crash (same tolerance as audit.py::_period_days for legacy records)."""
    best, best_overlap = None, -1
    for tr in test_runs:
        period = tr.get("period")
        if not period or len(period) != 2 or not period[0] or not period[1]:
            continue
        try:
            start, end = _parse_date(period[0]), _parse_date(period[1])
        except ValueError:
            continue
        overlap = _overlap_days(start, end, date_from, date_to)
        if overlap is not None and overlap > best_overlap:
            best, best_overlap = tr, overlap
    return best


def _row_for_match(doc: dict, test_run: dict) -> dict:
    period = test_run.get("period", [None, None])
    row = {
        "symbol": doc.get("symbol"),
        "run_id": doc.get("run_id"),
        "created_at": doc.get("created_at"),
        "user": doc.get("worker", {}).get("nick"),
        "direction": doc.get("direction"),
        "period_start": period[0],
        "period_end": period[1],
        "engine": test_run.get("engine"),
        "recovery_factor": _metric(test_run, "recovery_factor"),
        "profit": _metric(test_run, "profit"),
        "equity_dd": _metric(test_run, "equity_dd"),
        "trades": _metric(test_run, "trades"),
        "sharpe_ratio": _metric(test_run, "sharpe_ratio"),
        "ulcer_index": _metric(test_run, "ulcer_index"),
        "martin_ratio": _metric(test_run, "martin_ratio"),
        "status": "ok",
    }
    # Config fields are available as columns too (e.g. "grid_step_base_pips_buy")
    # without being in DEFAULT_COLUMNS - added last so they never shadow
    # the fixed fields above (config key names don't collide with them in
    # practice, but this ordering makes that a guarantee, not an accident).
    config = doc.get("config", {})
    # mt5_compatible/mt5_compat_reasons (task #62/#96 follow-up, 2026-07-18):
    # same canonical check store.py/gui/server.py's browse-mode rows use
    # (search_space.compat_flags_from_fields) - vol_ratio_min/max default to
    # SupervisorConfig's own (0.5, 3.0) when a doc predates this field,
    # never an implicit 1.0/1.0 pin (see store.py's identical fallback).
    from .. import search_space
    compat = search_space.compat_flags_from_fields(
        config.get("use_adx_gate", True), config.get("use_probe", False),
        config.get("vol_ratio_min", 0.5), config.get("vol_ratio_max", 3.0),
    )
    return {**config, **row, **compat}


def _not_tested_row(request: dict) -> dict:
    return {
        "symbol": request["symbol"],
        "run_id": None,
        "created_at": None,
        "user": None,
        "direction": None,
        "period_start": request.get("date_from"),
        "period_end": request.get("date_to"),
        "engine": None,
        "recovery_factor": None,
        "profit": None,
        "equity_dd": None,
        "trades": None,
        "sharpe_ratio": None,
        "ulcer_index": None,
        "martin_ratio": None,
        "status": "not_tested",
    }


def _sort_key(value):
    # None sorts after every real value regardless of direction (handled
    # by sorted()'s reverse=... flipping the whole order, not this key) -
    # (is_none, value) puts every None-valued row in one group via the
    # first element; the second element is only ever compared between two
    # rows whose first elements are equal, i.e. either both real values of
    # the column's own type (directly comparable) or both None (where the
    # placeholder 0 on both sides never actually gets compared to a
    # differently-typed real value).
    return (value is None, value if value is not None else 0)


def not_tested_row_to_ticket(row: dict, catalog_dir: str, n_trials: int = 30,
                              priority: int = 0, **campaign_kwargs) -> list[dict]:
    """O3/N2's shared "gap -> task" conversion (ROADMAP.md's explicit ask:
    ONE function, used by both O3's future GUI button and this repo's
    G1-parity CLI - not two implementations of the same idea). Turns ONE
    query_catalog() status="not_tested" placeholder row (module docstring
    above, _not_tested_row()) into the ticket(s) needed to actually close
    that gap.

    Unlike N2's stale_cards_needing_tickets() (freshness.py) - which always
    emits a single "extend" ticket, because a stale card already HAS a
    run_id/config to extend - a not_tested row has neither: nothing was
    ever computed for this (symbol, period) at all. The closest existing
    task_types.py types are "fetch_ticks" (the window may not even have
    tick history cached yet - the catalog gap could be a data gap, not
    just an untested-config gap) and "campaign" (actually search/test the
    symbol over the requested period). Both are queued, fetch_ticks first
    by construction (a campaign that starts before its own tick fetch
    finishes would just fail or silently run on a partial window) - the
    demon's own priority/FIFO ordering (queue_store.py) decides real
    scheduling, this only fixes their RELATIVE order when priorities tie.

    Returns a list of kwargs dicts shaped for QueueStore.add(type, args,
    priority, note) - deliberately NOT calling .add() itself, so this stays
    a pure function callers can unit-test without touching a real queue
    directory (same reasoning freshness.py's stale_cards_needing_tickets()
    documents for its own "decide, don't act" boundary) and so a caller
    can dedup against already-queued tickets first, the same caution
    scripts/enqueue_stale_extensions.py already applies for N2 - see
    scripts/query_catalog.py's --enqueue-gaps for the actual QueueStore.add()
    call site.

    row: one row from query_catalog()'s output with status == "not_tested"
    (must carry at least symbol/period_start/period_end - true of every row
    query_catalog() itself produces via DEFAULT_COLUMNS or any --columns
    superset that includes them; a caller who filtered those columns out
    gets a clear ValueError here rather than a ticket with symbol=None).
    catalog_dir: passed through as the campaign ticket's own catalog_dir
    arg (task_types.py's _campaign builder) - the SAME catalog this query
    ran against, so the campaign's result lands where the gap was found.
    n_trials/priority/**campaign_kwargs: forwarded to the campaign ticket's
    args (task_types.py's _campaign builder accepts full_recipe/max_workers/
    remote/remote_host/... - anything else a caller wants tunable per call
    rather than hardcoded here)."""
    if row.get("status") != "not_tested":
        raise ValueError(
            f"not_tested_row_to_ticket expects a status='not_tested' row, got {row.get('status')!r}"
        )
    symbol = row.get("symbol")
    date_from = row.get("period_start")
    date_to = row.get("period_end")
    if not symbol or not date_from or not date_to:
        raise ValueError(
            f"row is missing symbol/period_start/period_end (make sure --columns/columns= "
            f"includes them): {row!r}"
        )

    note = f"O3 gap->task: {symbol} {date_from}..{date_to} had no catalog coverage"
    return [
        {
            "type": "fetch_ticks",
            "args": {"symbol": symbol, "date_from": date_from, "date_to": date_to},
            "priority": priority,
            "note": note,
        },
        {
            "type": "campaign",
            "args": {
                "symbol": symbol, "date_from": date_from, "date_to": date_to,
                "n_trials": n_trials, "catalog_dir": catalog_dir,
                **campaign_kwargs,
            },
            "priority": priority,
            "note": note,
        },
    ]


def query_catalog(
    catalog: RunCatalog,
    requests: list[dict],
    columns: list[str] | None = None,
    sort_by: str | None = None,
    descending: bool = False,
) -> list[dict]:
    """O1/O2: runs one or more {"symbol", "date_from", "date_to"} requests
    against `catalog` and returns a flat list of row dicts - MULTIPLE
    requests (O2's "EURUSD + AUDGBP 2022 as one query") are just multiple
    entries in `requests`, concatenated into one result list rather than
    returned as separate per-request buckets, so sort_by can order across
    the whole combined result the way a database browser's column sort
    would.

    columns: which fields to keep per row (module docstring: DEFAULT_COLUMNS
    if omitted). Any key a matched row can carry works, including config
    fields (e.g. "grid_step_base_pips_buy") not in the default set -
    requesting an unknown column name is not an error, it just comes back
    as None on every row (same tolerant style as the rest of this
    codebase's dict.get() based readers).

    sort_by/descending: plain Python sorted() over the returned rows
    (catalog sizes here are "dozens to low thousands", per this project's
    own stated scale - pushing this into SQL would add complexity for no
    real benefit). None-valued cells sort after every real value in either
    direction (see _sort_key).

    Returns one row per MATCHED card per request, plus exactly one
    status="not_tested" placeholder row per request that matched nothing
    at all (module docstring's O3 requirement - never silently drops a
    request that found no data)."""
    columns = list(columns) if columns else list(DEFAULT_COLUMNS)
    runs_df = catalog.all_runs()

    rows = []
    for request in requests:
        symbol = request["symbol"]
        date_from = _parse_date(request["date_from"])
        date_to = _parse_date(request["date_to"])

        candidate_ids = runs_df.loc[runs_df["symbol"] == symbol, "run_id"] if not runs_df.empty else []
        matched_any = False
        for run_id in candidate_ids:
            doc = catalog.get_document(run_id)
            test_run = _best_matching_test_run(doc.get("test_runs", []), date_from, date_to)
            if test_run is not None:
                matched_any = True
                full_row = _row_for_match(doc, test_run)
                rows.append({c: full_row.get(c) for c in columns})

        if not matched_any:
            full_row = _not_tested_row(request)
            rows.append({c: full_row.get(c) for c in columns})

    if sort_by:
        rows.sort(key=lambda r: _sort_key(r.get(sort_by)), reverse=descending)
    return rows
