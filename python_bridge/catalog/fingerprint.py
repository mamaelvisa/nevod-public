"""One fingerprint of the INPUT of a run, for every reuse and resume key (T-504).

Six reviewers found the same defect independently (rv-loadtest F01, rv-bridge-2
H1, rv-bridge-3 F3, rv-shared-1 H6, rv-drivers-3 H3, rv-shared-3 H2): a stored
result is handed back by a key that leaves out part of what produced it - the
symbol, the deposit, ledger_sweep, the cost recipe, the window, the worker
flags, the config - so old money is presented as new. Every such key now goes
through config_fingerprint(), and a stored result is reusable only when the
fingerprint it RECORDED equals the one requested. A stored result that recorded
none is "unknown": never reused, never deleted.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime

#: bump when the canonical form changes, so an old fingerprint can never equal
#: a new one by accident.
FINGERPRINT_VERSION = 1


def _canon(value):
    """Canonical JSON-ready form: dicts by sorted key, tuples as lists, an
    integral float as an int (a config read back from JSON carries 1.0 where
    the sampler wrote 1 - the same input must give the same key), bool kept as
    bool (True is an on/off switch, not the number 1), dates as ISO text."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isfinite(value) and value == int(value):
            return int(value)
        return repr(value)          # repr is exact and stable for a float
    if isinstance(value, datetime):
        if (value.hour, value.minute, value.second, value.microsecond) == (0, 0, 0, 0):
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _canon(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_canon(v) for v in value]
    if hasattr(value, "item"):      # numpy scalar
        return _canon(value.item())
    return str(value)


def _canon_window_end(value):
    """A window bound: '2024-01-01', date(2024,1,1) and datetime(2024,1,1)
    are the same bound; a bound with a time of day keeps it."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    return _canon(value)


def config_fingerprint(config: dict, window: tuple, worker_flags=None, deposit=None,
                       ledger_sweep=None, recipe: dict | None = None,
                       engine_fp: str | None = None) -> str:
    """sha1 hex of a canonical JSON of everything that changes a run's numbers.

    IN (each part as given; the caller passes what its run actually used):
      config       - the full config dict, INCLUDING symbol and direction when
                     the caller has them and the exec fields (force_max_spread,
                     max_spread, spread_pad_pips) - unlike catalog/hashing.py's
                     param_hash, nothing is dropped for equalling a default,
                     because a default that later changes changes the run too;
      window       - (from, to), at the resolution given (a time of day kept);
      worker_flags - the worker argv as a list, ORDER KEPT (flags are pairs);
      deposit, ledger_sweep - the money rule;
      recipe       - the cost recipe (spread_pad, swap, commission, delay,
                     stop_out, leverage, ...), a dict;
      engine_fp    - an identifier of the core (provenance core_sha256).
    DELIBERATELY OUT: host, timestamps, git commit and anything else that
    names WHERE or WHEN a run happened rather than WHAT was computed - they
    would make every card unreusable without making any of them more right.

    Stable across dict key order and across int 1 versus float 1.0 (and a
    window bound given as str, date or midnight datetime). A part left as
    None is recorded as None, so "not stated" never equals "stated".
    """
    payload = {
        "v": FINGERPRINT_VERSION,
        "config": _canon(dict(config or {})),
        "window": [_canon_window_end(w) for w in (window or ())],
        "worker_flags": None if worker_flags is None else [str(f) for f in worker_flags],
        "deposit": _canon(deposit),
        "ledger_sweep": None if ledger_sweep is None else bool(ledger_sweep),
        "recipe": _canon(recipe),
        "engine_fp": engine_fp,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


#: the key a card or a test_run entry carries its fingerprint under.
FP_KEY = "input_fp"


def fp_state(stored: dict | None, requested: str) -> str:
    """'match' | 'mismatch' | 'unknown' (the stored record has no fingerprint -
    written before T-504; read, never reused, never deleted)."""
    got = (stored or {}).get(FP_KEY)
    if not got:
        return "unknown"
    return "match" if got == requested else "mismatch"


#: the payload key that says a worker KNEW the selective risk-off lever (T-514):
#: engine/riskoff.stats_payload, written by loadtest/supervisor_worker only when
#: the CONFIG asks for the lever.
LEVER_MARKER = "riskoff_stats"


def lever_marker_missing(config, stored) -> bool:
    """True when `config` asks for the selective risk-off lever and `stored` -
    a study card (the key sits in its payload) or a test_run / result dict (the
    key may sit on it) - carries no `riskoff_stats` (T-523, R4).

    WHY A MATCHING FINGERPRINT IS NOT ENOUGH. run_one_trial keeps only the
    config keys its own SupervisorConfig knows and drops the rest silently, so a
    worker running a stale copy of the code returns the OFF run for a config
    that asked for the lever; the card is then STORED under the lever-ON
    fingerprint (the fingerprint is computed from the request, not from what the
    worker did) and every later resume answers "match" - while the payload lacks
    the one marker the lever added to make exactly this visible. A config that
    does not ask for the lever (every ordinary card) is never touched by this
    test; for one that does, a result without the marker is read as "this run did
    not execute the rule": not reusable, never deleted - the same standing as a
    card with no fingerprint at all. Anything that reuses a stored result by its
    input fingerprint asks this as well (study._resume_refusal and
    freshness.find_reusable_result do; the lab scripts that keep their own
    fingerprint compares - config_ab, t190_step_wf, v2_champion_judge - do not
    yet)."""
    if not config:
        return False
    import types
    from python_bridge.engine.riskoff import config_fields_set
    cfg = types.SimpleNamespace(**config) if isinstance(config, dict) else config
    if not config_fields_set(cfg):
        return False
    s = stored if isinstance(stored, dict) else {}
    if LEVER_MARKER in s:
        return False
    payload = s.get("payload")
    return not (isinstance(payload, dict) and LEVER_MARKER in payload)


def archive_superseded(path: str, rows: list) -> None:
    """Append rows that are no longer reusable (another input, no fingerprint,
    an error) to a JSON-list sidecar instead of dropping them: a result paid
    for with machine time is evidence, and a reader must be able to tell a
    superseded row from a missing one. Atomic (tmp + os.replace)."""
    import os
    if not rows:
        return
    old = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = []
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(list(old) + list(rows), f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, path)
