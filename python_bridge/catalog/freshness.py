# -*- coding: utf-8 -*-
"""Catalog freshness (ROADMAP.md §N, 2026-07-12): "green" cards age as real
time passes them by, and a card's own recorded characteristics can drift
once it's re-tested over the missing period. Two independent checks:

- staleness (N1): is a card's latest tested window too far behind today?
  Pure SQL over the EXISTING test_runs table (period_end/tested_at are
  already indexed columns - store.py's RunCatalog.query() is the escape
  hatch this reuses, no schema change needed).
- drift (N4): once a stale card gets an EXTENSION test_run (the missing
  period, freshly computed), does its trading behavior still look like
  the same set, or did something change? Compares NORMALIZED (rate-based)
  fields, not raw period totals - two windows of different length are not
  directly comparable on raw profit/trade-count, only on a per-time rate
  or an already-scale-invariant ratio like recovery_factor.

Deliberately NOT built here (ROADMAP.md's own open questions, unresolved):
what happens when a card DOES drift outside tolerance (new A2 hypothesis?
a review flag? something else) - this module only reports the verdict,
callers decide what to do with a "drifted" result.

find_reusable_result() (M4, red-ocean dedup) lives here too rather than in
catalog/store.py because reusing a catalog hit is ONLY safe once freshness
is accounted for - a stale match reused blind is a correctness bug, not an
optimization (ROADMAP.md's own words on this). RunCatalog.find_by_param_hash()
already existed (config-only match, no period folding today - see its own
docstring) but was never called from anywhere before this; this module adds
the period+freshness layer that makes it safe to actually wire into a
campaign's trial loop.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .fingerprint import FP_KEY, lever_marker_missing

DEFAULT_STALE_AFTER_DAYS = 90  # ROADMAP.md's "3 months" example; flat for
# every symbol today - the open question ("fixed or per-symbol/per-
# volatility") stays open, this is a reasonable default, not a decision.

# N4 default tolerances - see docstring below for what each field means and
# why these particular numbers. All comparisons are RELATIVE (fraction of
# the original value), so they scale with however profitable/active a set
# naturally is instead of using one absolute number for every config.
DEFAULT_TOLERANCES = {
    "recovery_factor": 0.35,   # +/- 35% relative - already scale-invariant
                                # (net_profit / max_drawdown), but genuinely
                                # noisy over a short extension window
    "trades_per_day": 0.40,    # +/- 40% relative - trade CADENCE is the
                                # closest thing to a style fingerprint; a
                                # short extension window is noisier than the
                                # original's longer one, hence the wider band
    "seismo_score": 15.0,      # ABSOLUTE points on the 0-100 scale, not
                                # relative (a relative tolerance on a score
                                # that can legitimately be near 0 blows up)
}


def find_stale_run_ids(catalog, stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
                        engine: str = "python", now: datetime | None = None) -> list[dict]:
    """N1: cards whose LATEST test_run (for the given engine - "python" by
    default, the fast worker's own results; pass "mt5" to check real-MT5
    verification staleness instead, a different question) covers a period
    ending more than stale_after_days before `now` (default: this moment,
    UTC). One shared SQL query over the whole catalog, not one JSON read
    per card - stays cheap at any catalog size.

    Returns a list of {"run_id", "symbol", "latest_period_end",
    "days_stale"} dicts, oldest-first. A card with NO test_runs at all for
    this engine is NOT included here - that's D2's job (an unfinished card
    is a different problem than a stale one), not this function's."""
    now = now or datetime.now(timezone.utc)
    df = catalog.query(
        "SELECT r.run_id, r.symbol, MAX(t.period_end) AS latest_period_end "
        "FROM runs r JOIN test_runs t ON t.run_id = r.run_id "
        "WHERE t.engine = ? "
        "GROUP BY r.run_id, r.symbol",
        (engine,),
    )
    out = []
    for row in df.itertuples(index=False):
        if not row.latest_period_end:
            continue
        period_end = _parse_date(row.latest_period_end)
        days_stale = (now.date() - period_end.date()).days
        if days_stale > stale_after_days:
            out.append({
                "run_id": row.run_id,
                "symbol": row.symbol,
                "latest_period_end": row.latest_period_end,
                "days_stale": days_stale,
            })
    out.sort(key=lambda r: -r["days_stale"])
    return out


def _parse_date(s: str) -> datetime:
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def extension_fingerprint(metrics: dict, period_days: float) -> dict:
    """Reduces one test_run's stored metrics (the catalog document's own
    test_runs[] entry shape: recovery_factor/trades/... - see
    catalog/store.py's schema docstring) to the RATE-based fields N4
    actually compares. period_days must be > 0 (the caller's own period
    start/end difference) - trades alone is meaningless without it."""
    trades = metrics.get("trades")
    return {
        "recovery_factor": metrics.get("recovery_factor"),
        "trades_per_day": (trades / period_days) if trades is not None and period_days > 0 else None,
        "seismo_score": metrics.get("seismo_score"),  # optional - only present
                                                       # when the caller ran
                                                       # seismo.seismo_components()
                                                       # over this test_run
    }


def drift_check(original: dict, extension: dict,
                 tolerances: dict | None = None) -> dict:
    """N4: compares two extension_fingerprint() outputs (the card's
    ORIGINAL characteristics vs. the freshly-computed EXTENSION period's).
    A field missing from EITHER side is skipped (not a fail - can't judge
    drift on data that doesn't exist, e.g. seismo_score when the caller
    never computed it for one side).

    Returns {"within_tolerance": bool, "fields": {name: {"original":...,
    "extension":..., "delta":..., "within_tolerance": bool}}} - the overall
    verdict is True only if EVERY comparable field is within tolerance.
    What to DO with a "drifted" verdict (new hypothesis? review flag?) is
    deliberately left to the caller - see module docstring."""
    tolerances = tolerances or DEFAULT_TOLERANCES
    fields = {}
    for name, tol in tolerances.items():
        o, e = original.get(name), extension.get(name)
        if o is None or e is None:
            continue
        delta = e - o
        if name == "seismo_score":
            ok = abs(delta) <= tol
        else:
            # relative tolerance - guard against o == 0 (nothing to divide by,
            # judge on the absolute delta being small in an absolute sense)
            ok = abs(delta) <= tol * abs(o) if o != 0 else abs(delta) <= 0.01
        fields[name] = {"original": o, "extension": e, "delta": round(delta, 4),
                        "within_tolerance": ok}
    overall = all(f["within_tolerance"] for f in fields.values()) if fields else None
    return {"within_tolerance": overall, "fields": fields}


def stale_cards_needing_tickets(catalog, already_queued_run_ids: set,
                                 stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
                                 symbol: str | None = None, now: datetime | None = None) -> list[dict]:
    """N2: find_stale_run_ids() results that DON'T already have an "extend"
    ticket pending (already_queued_run_ids - the caller passes whatever
    run_ids a manager.queue_store.QueueStore already has an "extend" ticket
    for, of any state, so a repeated daily scan doesn't pile up duplicate
    tickets for a card nobody's gotten to yet). Pure function, no queue I/O
    of its own - scripts/enqueue_stale_extensions.py does the actual
    QueueStore.add() calls; this just decides WHAT needs one."""
    stale = find_stale_run_ids(catalog, stale_after_days=stale_after_days, now=now)
    if symbol:
        stale = [s for s in stale if s["symbol"] == symbol]
    return [s for s in stale if s["run_id"] not in already_queued_run_ids]


def is_fresh(catalog, run_id: str, stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
             engine: str = "python", now: datetime | None = None) -> bool:
    """Single-run_id freshness check - the per-candidate-in-a-tight-loop
    sibling of find_stale_run_ids() (that one bulk-scans the WHOLE catalog
    with a GROUP BY; this one is a targeted single-row lookup, cheap enough
    to call once per red-ocean dedup candidate inside an Optuna trial loop
    that may run thousands of times). No test_run at all for this engine
    -> False (nothing to reuse, not "fresh")."""
    now = now or datetime.now(timezone.utc)
    df = catalog.query(
        "SELECT MAX(period_end) AS latest_period_end FROM test_runs "
        "WHERE run_id = ? AND engine = ?", (run_id, engine))
    latest = df.iloc[0]["latest_period_end"] if not df.empty else None
    if not latest:
        return False
    return (now.date() - _parse_date(latest).date()).days <= stale_after_days


def find_reusable_result(catalog, config: dict, period: tuple[str, str],
                          stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
                          engine: str = "python", now: datetime | None = None,
                          fingerprint: str | None = None) -> dict | None:
    """M4, red-ocean dedup: is there ALREADY a fresh, comparable result for
    this exact config in the catalog - stopped-out/blown-deposit cards very
    much included, they're valuable negative-space data, not just wins - so
    a caller can reuse it instead of recomputing?

    RunCatalog.find_by_param_hash(config) matches on PARAMETERS alone (no
    period folding - see that method's own docstring/this module's). That's
    necessary but not sufficient: a config tested on a DIFFERENT date range
    is a different experiment, not a duplicate. This function narrows
    find_by_param_hash's candidates down to ones that also have a test_run
    for THIS EXACT period (matched by period_start/period_end string
    equality - a candidate covering an overlapping-but-not-identical window
    is deliberately NOT treated as reusable here; that's a real limitation,
    not a silent gap: partial-period reuse needs its own extension-aware
    logic, see N2/the ROADMAP N section, not this function), then checks
    freshness (is_fresh) on the survivors. Returns the first fresh match's
    metrics dict (the test_runs[] entry, ready to hand back to a caller as
    "here's your answer, don't recompute") PLUS a "source_run_id" key
    merged in (the test_runs[] entry has no run_id of its own - it's
    nested inside its parent document - a caller tagging its own reused
    result with where it came from needs this), or None if nothing
    qualifies - the caller proceeds to a real trial exactly as before.

    Deliberately does NOT check core_sha256/provenance - a card computed on
    a different core version being silently treated as equivalent is
    ROADMAP.md's D4 concern (core-version staleness), not this function's
    (time staleness). Wire D4's check in alongside this one before trusting
    it across a core upgrade.

    T-504 (30.09): param_hash covers TUNABLE_FIELDS only, so an XAUUSD card
    with a 1 000 000 deposit was handed to an EURUSD 10 000 request, and a
    spread-stress config got the no-stress card of the same geometry
    (rv-loadtest F01, rv-bridge-2 H1, rv-tests-2 B1). A test_run is now
    reusable ONLY if it recorded an input fingerprint (catalog/fingerprint.py,
    key "input_fp") EQUAL to `fingerprint` - symbol, direction, deposit,
    ledger_sweep, exec/cost fields, window, worker flags and core all live in
    it. No fingerprint requested, or none recorded (every card written before
    T-504) = not reusable: an old card is read as "unknown", never trusted and
    never deleted. An error or pruned test_run is never an answer either
    (rv-bridge-2 H2: a transient disk-full FAIL came back as a scored dead
    config on the retry)."""
    if not fingerprint:
        return None
    candidates = catalog.find_by_param_hash(config)
    if not candidates:
        return None
    period = list(period)
    for run_id in candidates:
        doc = catalog.get_document(run_id)
        for test_run in doc.get("test_runs", []):
            if (test_run.get("engine") == engine
                    and test_run.get("period") == period
                    and test_run.get(FP_KEY) == fingerprint
                    and "error" not in test_run
                    and "pruned_reason" not in test_run
                    # T-523 (R4): a fingerprint match is the REQUEST's key; for a
                    # config that asks for the risk-off lever the stored run must
                    # also say the lever ran (riskoff_stats) - see
                    # fingerprint.lever_marker_missing
                    and not lever_marker_missing(config, test_run)
                    and is_fresh(catalog, run_id, stale_after_days, engine, now)):
                return {**test_run, "source_run_id": run_id}
    return None
