"""Deterministic hash of a candidate config's TUNABLE_FIELDS - the "fast
index" the user asked for: check this before launching a new optuna trial
or backtest pass to skip parameter/date-range combinations already tested,
instead of re-spending real MT5 wall-clock time (or even Python-engine CPU
time) on a duplicate.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json

from ..config import SupervisorConfig, TUNABLE_FIELDS

# The EA's own shipped defaults for every currently tunable field - the
# fixed reference point param_hash diffs against (2026-07-12). Symbol-
# independent for every field that's actually in TUNABLE_FIELDS today:
# only SEARCH_BANDS/AUTHOR_RANGES vary by symbol, and those bound the
# SAMPLER, never the dataclass's own default value.
_BASELINE = dataclasses.asdict(SupervisorConfig(symbol=""))
_MISSING = object()


def param_hash(config: dict, period: tuple[str, str] | None = None) -> str:
    """config: a dict with (at least) TUNABLE_FIELDS keys - extra keys are
    ignored so callers can pass a full SupervisorConfig.__dict__ or similar
    without pre-filtering. period, if given, is folded into the hash too -
    the same parameter combination tested on a DIFFERENT date range is a
    different (still worth running) experiment, not a duplicate.

    Only fields that DIFFER from the EA's own shipped default enter the
    hash (2026-07-12) - not a raw dump of every TUNABLE_FIELDS entry. This
    makes the hash invariant to TUNABLE_FIELDS simply GROWING: a brand-new
    field, left at its (EA-matching) default, contributes nothing to the
    hash whether or not the caller's config dict even has the key - so a
    config identical to an existing catalog card in every field that
    ALREADY existed still dedups against it after the next expansion,
    instead of every prior card silently going stale (as happened when
    TUNABLE_FIELDS grew ~15->~117 across 2026-07-11/12 - see catalog/
    store.py's docstring). A field actually set away from its default
    still hashes exactly as before - only "untouched, newly-added field"
    stops mattering.

    This IS itself a one-time break versus every hash computed before
    this fix (a diff-based payload is byte-different from the old raw
    dump even for the same config) - documented, not migrated, same
    policy as the field-growth break it replaces. Every FUTURE
    TUNABLE_FIELDS growth with a sane (EA-matching) default should no
    longer need this kind of fix again.

    Truncated to 16 hex chars (64 bits) - collision risk is negligible for
    a catalog of any realistic size, and it keeps filenames/output short.
    """
    relevant = {k: config[k] for k in TUNABLE_FIELDS
                if k in config and config[k] != _BASELINE.get(k, _MISSING)}
    payload = {"params": relevant, "period": list(period) if period else None}
    blob = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
