"""D2 - "unfinished cards" audit (ROADMAP.md D2, PERSONAL/CORE half only -
"offer to the community" is M3's Phase-2 extension, out of scope here).

A card is "unfinished" if either:
  - it has NEVER been tested at all (`test_runs` is empty) - e.g. an Optuna
    trial that got pruned before running, or a campaign interrupted right
    after `create_run()` but before the first `add_test_result()`; or
  - it HAS been tested, but its longest `test_runs` period covers
    meaningfully LESS time than what OTHER cards of the SAME symbol in the
    SAME catalog were tested over. This is a per-catalog RELATIVE
    comparison, not a hardcoded absolute window - different symbols/
    campaigns legitimately use different standard windows (LAB_MANUAL.md's
    "full recipe" default is EURUSD 2025-01-01..2025-06-01, but that's just
    one example among possibly many, never baked in here).

Deliberately NOT attempted here (see ROADMAP.md D2/A2/M3): ranking
candidates by how "interesting" they are - that's an open design question
(automatic scoring vs. manual curation, undecided) and explicitly out of
scope. This module only answers the objective, checkable question "is this
card unfinished," not "is it worth finishing first" - a human reads the
list and decides.
"""

from __future__ import annotations

import statistics
from datetime import date

from .store import RunCatalog

# A short-window flag needs at least this many OTHER tested same-symbol
# cards to compare against - one or two peers is too thin a sample to call
# any one card "shorter than peers" (could just be normal variance, or the
# lone peer could itself be the odd one out).
DEFAULT_MIN_PEERS = 2

# A tested card's longest period must be below this fraction of the peer
# median to get flagged. 0.5 = "less than half the typical window for this
# symbol" - loose enough to not flag ordinary variance between comparable
# full-length runs, tight enough to catch a clearly truncated card (e.g. a
# pruned trial that only completed a smoke-test window).
DEFAULT_SHORT_WINDOW_RATIO = 0.5

# Config fields surfaced in the report as a compact identity summary -
# not the full ~180-field TUNABLE_FIELDS dump (config.py), just enough for
# a human to recognize which set this is at a glance. Covers both the
# buy/sell-independent field names (2026-07 search-space expansion) and
# the older symmetric names, whichever the document actually has.
_SUMMARY_FIELDS = (
    "grid_step_base_pips", "grid_step_base_pips_buy", "grid_step_base_pips_sell",
    "take_proffit_base_pips", "take_proffit_base_pips_buy", "take_proffit_base_pips_sell",
    "multi_lots_factor_base", "multi_lots_factor_base_buy", "multi_lots_factor_base_sell",
    "mult_stop_base", "mult_stop_base_buy", "mult_stop_base_sell",
    "max_lot_base", "max_lot_base_buy", "max_lot_base_sell",
    "adx_trend_threshold", "adx_release_threshold",
)


def _period_days(period) -> float | None:
    """period: [start_iso, end_iso] as stored in a test_run entry. Returns
    the span in days, or None if either date is missing/unparseable - some
    legacy entries may carry partial/odd period data; skip those rather
    than crashing the whole audit over one bad record."""
    if not period or len(period) != 2 or not period[0] or not period[1]:
        return None
    try:
        start = date.fromisoformat(str(period[0])[:10])
        end = date.fromisoformat(str(period[1])[:10])
    except ValueError:
        return None
    return (end - start).days


def _longest_period_days(test_runs: list[dict]) -> float | None:
    """A card's own best-covered window - it gets credit for its LONGEST
    test_run, not penalized for also carrying a short probe run alongside
    a full one (multiple periods accumulate onto one document over time,
    see store.py's module docstring)."""
    days = [d for tr in test_runs for d in (_period_days(tr.get("period")),) if d is not None]
    return max(days) if days else None


def _config_summary(config: dict) -> dict:
    return {k: config[k] for k in _SUMMARY_FIELDS if k in config}


def find_unfinished_cards(
    catalog: RunCatalog,
    short_window_ratio: float = DEFAULT_SHORT_WINDOW_RATIO,
    min_peers: int = DEFAULT_MIN_PEERS,
) -> list[dict]:
    """Scans every card in `catalog` and returns the ones matching D2's
    "unfinished" criteria (module docstring above): never tested at all,
    or tested over a window much shorter than peer cards of the same
    symbol. One pass over `all_runs()` + `get_document()` per card - cheap
    relative to opening every document by hand, which is the whole point.
    No ranking by "interestingness" (see module docstring) - just the
    objective flag plus enough peer context for a human to act on it.

    Returns a list of dicts, one per candidate:
      run_id, symbol, direction, config_summary (a few key fields, not the
      full config), reason ("never_tested" | "short_window"),
      longest_period_days (None for never_tested), peer_median_days (None
      unless reason == "short_window"), peer_count (0 unless reason ==
      "short_window").
    Sorted by (symbol, run_id) for stable, scannable output - not by any
    interestingness score.
    """
    runs_df = catalog.all_runs()

    # First pass: read every document once, bucket each TESTED card's
    # longest period by symbol. A symbol made up entirely of untested
    # cards has no peer window to compare a short one against - only
    # cards that actually have test_runs contribute to the peer pool.
    docs = {}
    longest_by_symbol: dict[str, list[float]] = {}
    for run_id in runs_df["run_id"]:
        doc = catalog.get_document(run_id)
        docs[run_id] = doc
        longest = _longest_period_days(doc.get("test_runs", []))
        if longest is not None:
            longest_by_symbol.setdefault(doc["symbol"], []).append(longest)

    candidates = []
    for run_id, doc in docs.items():
        symbol = doc["symbol"]
        test_runs = doc.get("test_runs", [])
        base = {
            "run_id": run_id,
            "symbol": symbol,
            "direction": doc.get("direction"),
            "config_summary": _config_summary(doc.get("config", {})),
        }

        if not test_runs:
            candidates.append({
                **base,
                "reason": "never_tested",
                "longest_period_days": None,
                "peer_median_days": None,
                "peer_count": 0,
            })
            continue

        longest = _longest_period_days(test_runs)
        if longest is None:
            # every test_run entry had unparseable/missing period data -
            # this card WAS tested, just not comparably measurable; don't
            # call it "never tested" and don't guess a window length.
            continue

        # peer pool = other same-symbol tested cards, excluding this
        # card's own contribution (compare against OTHERS, not partly
        # against itself). Removing one occurrence of `longest` by value
        # is correct even when it happens to tie another card's value -
        # either occurrence removed leaves the same median.
        peer_pool = list(longest_by_symbol.get(symbol, []))
        try:
            peer_pool.remove(longest)
        except ValueError:
            pass
        if len(peer_pool) < min_peers:
            continue  # not enough same-symbol peers to call this "short"

        peer_median = statistics.median(peer_pool)
        if peer_median <= 0:
            continue
        if longest < short_window_ratio * peer_median:
            candidates.append({
                **base,
                "reason": "short_window",
                "longest_period_days": longest,
                "peer_median_days": peer_median,
                "peer_count": len(peer_pool),
            })

    candidates.sort(key=lambda c: (c["symbol"], c["run_id"]))
    return candidates
