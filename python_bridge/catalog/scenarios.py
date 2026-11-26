"""Scenario registry (ROADMAP.md U1/U3/U4/U5): a portable, shareable spec
for "how a hypothesis/question gets tested" - which parameters to sweep and
their ranges, symbol/window, the realism recipe (swap/commission/delay/
leverage/stop-out - LAB_MANUAL's "full recipe"), and a success-criteria
free-text field. Today this only exists implicitly as command-line
arguments to optimize_supervisor_config_fast.py's optimize() - a scenario
document makes it a first-class, saveable, reusable, hand-editable object
instead of a one-shot shell command nobody can reconstruct later.

U2 (distribute the SAME scenario to hypothesis participants, fanning out
through A1's queue) and U6 (an agent that WRITES scenarios under a ruleset)
are explicitly OUT of scope here - both need U1/U3 to exist first, and are
flagged in ROADMAP.md as later, separate design passes. This module only
covers: define the shape (U1), save/load/query it as a catalog card (U3),
and hand-edit it (U5). U4 ("usable outside any hypothesis") is not separate
code - it falls out of the schema simply never requiring a hypothesis_id
(see "hypothesis_id" below): create_scenario() never asks for one.

Deliberately a THIRD instance of the SAME pattern store.py (RunCatalog) and
hypotheses.py (HypothesisRegistry) already established, per store.py's
"kind" discriminator (added 2026-07-12 specifically so a catalog directory
can hold more than one document kind):
- JSON documents are the source of truth, one human-readable file per
  scenario;
- every document is sealed via provenance.seal() before being written -
  same worker{nick, worker_id}/checksum/hmac/seal_history block every run
  and hypothesis card gets;
- a SQLite table mirrors the JSON's summary fields in the SAME
  registry.sqlite3 file (not a fourth database), rebuildable from the JSON
  files via rebuild_index() if ever lost.

Schema (JSON document, schema_version 1):
{
  "schema_version": 1,
  "kind": "scenario",
  "scenario_id": "a1b2c3d4",
  "title": "ADX gate off, wide grid-step sweep on XAUUSD",
  "description": "free text - what's being tested and why, success criteria",
  "created_at": "2026-07-12T12:00:00+00:00",
  "updated_at": null,              # set by update_scenario(), null until first edit
  "hypothesis_id": null,           # OPTIONAL link to a HypothesisRegistry id - U4:
                                    # a scenario is fully usable with this left null
                                    # ("private"/L0 personal-work mode); U2's fan-out
                                    # to hypothesis participants is what would SET
                                    # this, not required to create/use a scenario.
  "symbol": "XAUUSD",
  "timeframe": "H1",
  "date_from": "2025-01-01",       # "YYYY-MM-DD", matches store.py's period fields
  "date_to": "2025-08-30",
  "direction": "both",             # "both" | "buy" | "sell" - optimize()'s own vocabulary
  "n_trials": 200,
  "seed": 42,
  "use_probe": false,
  "deposit": 10000.0,
  "margin_safety_fraction": 0.5,
  "grace_period_days": 21,
  "active_fields": ["grid_step_base_pips_buy", "grid_step_base_pips_sell"],
                                    # which params to sweep - suggest_config()'s own
                                    # vocabulary (search_space.py); every trial
                                    # samples exactly these, everything else is a
                                    # plain copy from baseline_overrides/EA defaults
  "baseline_overrides": null,      # dict of TUNABLE_FIELDS -> value, DIFF-FROM-EA-
                                    # DEFAULT only (same convention as hashing.py's
                                    # param_hash - see that module's docstring for
                                    # why: invariant to TUNABLE_FIELDS simply
                                    # growing). null means "start from pure EA-
                                    # shipped defaults" (SupervisorConfig(symbol,
                                    # timeframe), optimize()'s own baseline=None
                                    # meaning) - the U1 spec's explicit requirement.
  "recipe": {                      # LAB_MANUAL's "full recipe" - realism flags
                                    # forwarded to optimize() essentially verbatim;
                                    # every key here is one of optimize()'s own
                                    # keyword arguments, same name, same default,
                                    # so translating this dict back into a real
                                    # campaign launch is a straight **spread (see
                                    # scenario_to_optimize_kwargs() below).
    "leverage": 500,               # margin pre-flight sizing (setka_leverage_requirement: 1:500, not 1:100)
    "account_leverage": 500,       # stop-out enforcement/calc - independent knob from the above in optimize()
    "check_stop_out": false,
    "stop_out_level_percent": 50.0,
    "enable_costs": false,
    "truncate_at_stop_out": false,
    "use_ledger_sweep": false,
    "enable_swap": false,
    "enable_commission": false,
    "delay_min_ms": 50,
    "delay_max_ms": 200,
    "skip_margin_check": false,    # ROADMAP.md V4
    "use_adx_gate": true,          # ROADMAP.md V5
    "skip_dedup": false            # ROADMAP.md M4
  }
}

Deliberately NOT in this schema: catalog_dir, scratch_dir, max_workers,
remote_host/remote_repo_path/remote_python/remote_cache_dir/
remote_max_workers - these are WHERE/HOW a campaign runs (this machine vs.
a remote worker, how many parallel slots), not WHAT is being tested. U1's
own framing is "a portable, shareable spec for how a hypothesis gets
tested" - infra placement is U2's concern (distribution to workers,
explicitly out of scope here) and would make a scenario document
non-portable (a remote_host baked into a shared scenario would point every
recipient's machine at one operator's box). scenario_to_optimize_kwargs()
below takes catalog_dir as a separate argument for exactly this reason.

Model=4/tick-testing ([[setka_tick_testing_requirement]]) is not a
scenario field: optimize_supervisor_config_fast.py's Python engine always
replays real ticks (there is no Model=N choice to make in this path at
all - that knob only exists in real-MT5 Strategy Tester runs, a different
script). Nothing here re-introduces a lower-fidelity mode.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3

from . import cardfile
import threading
import uuid
from datetime import datetime, timezone

import pandas as pd

from ..config import TUNABLE_FIELDS, SupervisorConfig
from ..provenance import seal
from ..search_space import DEFAULT_ACTIVE_FIELDS

SCENARIO_SCHEMA_VERSION = 1

# Mirrors optimize_supervisor_config_fast.py::optimize()'s own defaults for
# every realism-recipe keyword argument - a scenario that doesn't override a
# recipe field behaves exactly like calling optimize() without passing that
# argument, so "create a scenario, don't touch recipe" is a no-op versus
# today's implicit CLI-argument workflow.
DEFAULT_RECIPE = {
    "leverage": 500,
    "account_leverage": 500,
    "check_stop_out": False,
    "stop_out_level_percent": 50.0,
    "enable_costs": False,
    "truncate_at_stop_out": False,
    "use_ledger_sweep": False,
    "enable_swap": False,
    "enable_commission": False,
    "delay_min_ms": 50,
    "delay_max_ms": 200,
    "skip_margin_check": False,
    "use_adx_gate": True,
    "skip_dedup": False,
}

# Doc keys that "make no sense to hand-edit" via update_scenario() - identity/
# provenance fields, not scenario content. Same spirit as hypotheses.py never
# letting a caller rewrite hypothesis_id/created_at out from under itself.
_PROTECTED_FIELDS = frozenset({"schema_version", "kind", "scenario_id", "created_at"})

_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS scenarios (
    scenario_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    symbol TEXT NOT NULL,
    hypothesis_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT,
    file_path TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scenarios_symbol ON scenarios(symbol);
CREATE INDEX IF NOT EXISTS idx_scenarios_hypothesis_id ON scenarios(hypothesis_id);
"""

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def _safe(s: str) -> str:
    return _FILENAME_UNSAFE.sub("_", s)


def _validate_active_fields(active_fields) -> None:
    unknown = set(active_fields) - set(TUNABLE_FIELDS)
    if unknown:
        raise ValueError(f"active_fields contains unknown field(s): {sorted(unknown)} "
                          f"(not in config.TUNABLE_FIELDS)")


def _validate_baseline_overrides(baseline_overrides: dict | None) -> None:
    if not baseline_overrides:
        return
    unknown = set(baseline_overrides) - set(TUNABLE_FIELDS)
    if unknown:
        raise ValueError(f"baseline_overrides contains unknown field(s): {sorted(unknown)} "
                          f"(not in config.TUNABLE_FIELDS)")


class ScenarioRegistry:
    """Thread-safe (own lock, same reasoning as RunCatalog/HypothesisRegistry
    - see store.py's class docstring)."""

    def __init__(self, root_dir: str):
        self.root_dir = root_dir
        os.makedirs(root_dir, exist_ok=True)
        self.db_path = os.path.join(root_dir, "registry.sqlite3")
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.executescript(_DB_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # --- writing -----------------------------------------------------------

    def create_scenario(
        self,
        title: str,
        symbol: str,
        date_from: str,
        date_to: str,
        description: str = "",
        hypothesis_id: str | None = None,
        timeframe: str = "H1",
        direction: str = "both",
        n_trials: int = 200,
        seed: int = 42,
        use_probe: bool = False,
        deposit: float = 10000.0,
        margin_safety_fraction: float = 0.5,
        grace_period_days: int = 21,
        active_fields: tuple[str, ...] | list[str] | None = None,
        baseline_overrides: dict | None = None,
        recipe: dict | None = None,
    ) -> str:
        """title/description: free text - what's being tested, why, and
        (per U1) success criteria belong in description since there is no
        separate fixed-vocabulary field for them (same "no fixed vocabulary"
        choice hypotheses.py's verdict makes).

        hypothesis_id: OPTIONAL (U4) - leave None for a private/L0 scenario
        with no hypothesis context at all; nothing here requires one.

        active_fields: which params to sweep (search_space.py's own
        vocabulary) - defaults to search_space.DEFAULT_ACTIVE_FIELDS, same
        default optimize()/suggest_config() themselves use, so "create a
        scenario, don't touch active_fields" matches today's implicit
        default. Validated against TUNABLE_FIELDS immediately (typo guard,
        same check suggest_config() itself does) - a bad field name should
        fail at scenario-creation time, not months later at campaign launch.

        baseline_overrides: dict of TUNABLE_FIELDS -> value, ONLY the fields
        that differ from the EA's own shipped default (hashing.py's
        param_hash convention) - None means "pure EA defaults", the U1
        spec's explicit requirement. Also typo-guarded against TUNABLE_FIELDS.

        recipe: partial dict of realism-recipe overrides, merged over
        DEFAULT_RECIPE (missing keys keep the default) - see module
        docstring for the full key list. Unknown keys raise (typo guard);
        DEFAULT_RECIPE's key set is the only valid vocabulary since it
        mirrors optimize()'s own keyword arguments exactly.

        Returns the new scenario_id."""
        if active_fields is None:
            active_fields = DEFAULT_ACTIVE_FIELDS
        active_fields = list(active_fields)
        _validate_active_fields(active_fields)
        _validate_baseline_overrides(baseline_overrides)

        full_recipe = dict(DEFAULT_RECIPE)
        if recipe:
            unknown_recipe = set(recipe) - set(DEFAULT_RECIPE)
            if unknown_recipe:
                raise ValueError(f"recipe contains unknown field(s): {sorted(unknown_recipe)} "
                                  f"(not one of optimize()'s realism-recipe keyword arguments - "
                                  f"see DEFAULT_RECIPE)")
            full_recipe.update(recipe)

        with self._lock:
            scenario_id = uuid.uuid4().hex[:8]
            while self._get_row(scenario_id) is not None:  # astronomically unlikely, cheap to guard
                scenario_id = uuid.uuid4().hex[:8]

            created_at = datetime.now(timezone.utc).isoformat()
            doc = {
                "schema_version": SCENARIO_SCHEMA_VERSION,
                "kind": "scenario",
                "scenario_id": scenario_id,
                "title": title,
                "description": description,
                "created_at": created_at,
                "updated_at": None,
                "hypothesis_id": hypothesis_id,
                "symbol": symbol,
                "timeframe": timeframe,
                "date_from": date_from,
                "date_to": date_to,
                "direction": direction,
                "n_trials": n_trials,
                "seed": seed,
                "use_probe": use_probe,
                "deposit": deposit,
                "margin_safety_fraction": margin_safety_fraction,
                "grace_period_days": grace_period_days,
                "active_fields": active_fields,
                "baseline_overrides": baseline_overrides,
                "recipe": full_recipe,
            }
            file_path = self._write_doc(scenario_id, doc)

            self._conn.execute(
                "INSERT INTO scenarios (scenario_id, title, symbol, hypothesis_id, created_at, "
                "updated_at, file_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (scenario_id, title, symbol, hypothesis_id, created_at, None, file_path),
            )
            self._conn.commit()
            return scenario_id

    def update_scenario(self, scenario_id: str, /, **fields) -> None:
        """Hand-edit a saved scenario (U5) - e.g.
        update_scenario(sid, n_trials=400, active_fields=[...]).

        Any top-level document key EXCEPT _PROTECTED_FIELDS (schema_version/
        kind/scenario_id/created_at - identity, not content) may be passed.
        "recipe" is special-cased to a PARTIAL merge (only the keys passed
        get overwritten, same as create_scenario()'s own recipe= argument) -
        every other field is a plain replace, since active_fields/
        baseline_overrides are atomic collections a human editing a scenario
        means to fully replace, not merge key-by-key.

        active_fields/baseline_overrides, if passed, are re-validated against
        TUNABLE_FIELDS the same way create_scenario() validates them - a
        hand-edit typo should fail here, not silently narrow the search
        space at the next campaign launch.

        Renames the file if title/symbol changed (mirrors store.py's
        set_scores() renaming on every mutation - the filename IS the
        browsable "картотека" view)."""
        unknown = set(fields) & _PROTECTED_FIELDS
        if unknown:
            raise ValueError(f"cannot update protected field(s): {sorted(unknown)}")

        with self._lock:
            doc = self._read_doc(scenario_id)

            if "recipe" in fields:
                new_recipe = fields.pop("recipe")
                unknown_recipe = set(new_recipe) - set(DEFAULT_RECIPE)
                if unknown_recipe:
                    raise ValueError(f"recipe contains unknown field(s): {sorted(unknown_recipe)}")
                doc["recipe"] = {**doc.get("recipe", DEFAULT_RECIPE), **new_recipe}

            if "active_fields" in fields:
                fields["active_fields"] = list(fields["active_fields"])
                _validate_active_fields(fields["active_fields"])

            if "baseline_overrides" in fields:
                _validate_baseline_overrides(fields["baseline_overrides"])

            doc.update(fields)
            doc["updated_at"] = datetime.now(timezone.utc).isoformat()

            self._write_doc(scenario_id, doc, rename=True)

            self._conn.execute(
                "UPDATE scenarios SET title = ?, symbol = ?, hypothesis_id = ?, updated_at = ? "
                "WHERE scenario_id = ?",
                (doc["title"], doc["symbol"], doc["hypothesis_id"], doc["updated_at"], scenario_id),
            )
            self._conn.commit()

    # --- reading -------------------------------------------------------------

    def get_document(self, scenario_id: str) -> dict:
        with self._lock:
            return self._read_doc(scenario_id)

    def query_by_symbol(self, symbol: str) -> pd.DataFrame:
        with self._lock:
            return pd.read_sql_query(
                "SELECT * FROM scenarios WHERE symbol = ?", self._conn, params=(symbol,)
            )

    def query_by_hypothesis(self, hypothesis_id: str) -> pd.DataFrame:
        """Scenarios linked to a given hypothesis (U2's eventual fan-out
        target) - empty for any scenario created without one (U4)."""
        with self._lock:
            return pd.read_sql_query(
                "SELECT * FROM scenarios WHERE hypothesis_id = ?", self._conn, params=(hypothesis_id,)
            )

    def all_scenarios(self) -> pd.DataFrame:
        with self._lock:
            return pd.read_sql_query("SELECT * FROM scenarios", self._conn)

    def rebuild_index(self) -> int:
        """Rebuilds the SQLite table entirely from the JSON documents on
        disk - same rationale as RunCatalog/HypothesisRegistry.rebuild_index().
        Only processes files whose "kind" is "scenario" (a shared directory
        may also hold "run" and "hypothesis" documents). Returns how many
        scenario documents were (re-)indexed."""
        with self._lock:
            self._conn.executescript("DELETE FROM scenarios;")

            count = 0
            for name in cardfile.card_names(self.root_dir):
                path = os.path.join(self.root_dir, name)
                doc = cardfile.read_json(path)
                if doc.get("kind") != "scenario":
                    continue

                sid = doc["scenario_id"]
                self._conn.execute(
                    "INSERT INTO scenarios (scenario_id, title, symbol, hypothesis_id, created_at, "
                    "updated_at, file_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (sid, doc["title"], doc["symbol"], doc.get("hypothesis_id"),
                     doc["created_at"], doc.get("updated_at"), path),
                )
                count += 1

            self._conn.commit()
            return count

    # --- internal ------------------------------------------------------------

    def _get_row(self, scenario_id: str):
        cur = self._conn.execute(
            "SELECT scenario_id FROM scenarios WHERE scenario_id = ?", (scenario_id,)
        )
        return cur.fetchone()

    def _current_file_path(self, scenario_id: str) -> str:
        cur = self._conn.execute(
            "SELECT file_path FROM scenarios WHERE scenario_id = ?", (scenario_id,)
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError(f"unknown scenario_id {scenario_id!r}")
        return row[0]

    def _read_doc(self, scenario_id: str) -> dict:
        path = cardfile.resolve(self._current_file_path(scenario_id))
        if not os.path.exists(path):
            local = cardfile.resolve(os.path.join(self.root_dir, cardfile.plain_name(os.path.basename(path))))
            if os.path.exists(local):
                path = local
        return cardfile.read_json(path)

    def _filename_for(self, doc: dict) -> str:
        # "SCN" prefix keeps scenario cards visually distinct from run cards
        # (store.py's SYMBOL_score_score_score_DIR_id shape) and hypothesis
        # cards ("HYP_..." - hypotheses.py) when browsing a shared catalog
        # directory by eye.
        parts = ["SCN", doc["symbol"], doc["title"][:40], doc["scenario_id"]]
        return _safe("_".join(parts)) + ".json"

    def _write_doc(self, scenario_id: str, doc: dict, rename: bool = True) -> str:
        new_name = self._filename_for(doc)
        new_path = os.path.join(self.root_dir, new_name)

        old_row = self._get_row(scenario_id)
        if old_row is not None and rename:
            old_path = cardfile.resolve(self._current_file_path(scenario_id))
            if old_path != new_path and os.path.exists(old_path):
                os.remove(old_path)

        with open(new_path, "w", encoding="utf-8") as f:
            json.dump(seal(doc), f, indent=2, ensure_ascii=False)

        if old_row is not None:
            self._conn.execute(
                "UPDATE scenarios SET file_path = ? WHERE scenario_id = ?", (new_path, scenario_id)
            )
            self._conn.commit()

        return new_path


# --- translation to a real campaign launch (bonus, not gated by U1-U5) -----

# optimize()'s own keyword arguments that come STRAIGHT from a scenario
# document's top-level fields (name matches 1:1) - kept as an explicit list
# rather than "everything not in _INFRA_KEYS" so a future field rename on
# either side fails loudly (KeyError) instead of silently sending a stale
# argument name to optimize().
_TOP_LEVEL_KWARG_FIELDS = (
    "timeframe", "direction", "n_trials", "seed", "use_probe", "deposit",
    "margin_safety_fraction", "grace_period_days",
)


def scenario_to_optimize_kwargs(doc: dict, catalog_dir: str) -> dict:
    """Translates a saved scenario document back into the kwargs dict
    optimize_supervisor_config_fast.py::optimize() actually takes - this is
    what makes the format USEFUL rather than just storage (ROADMAP.md U1's
    implicit ask). catalog_dir is supplied by the CALLER, not read from the
    document - see module docstring on why infra placement (where results
    get written, which machine runs it) is deliberately not part of a
    portable scenario.

    Returns a dict suitable for optimize(**scenario_to_optimize_kwargs(doc,
    catalog_dir)) - covers every recipe field verbatim (dict key names
    match optimize()'s keyword argument names exactly by construction, see
    DEFAULT_RECIPE) plus symbol/date_from/date_to/active_fields/baseline.

    Deliberately excludes scratch_dir/max_workers/remote_* - execution
    placement, not part of "what is being tested" (U2's concern, out of
    scope here); the caller adds those separately if launching remotely."""
    kwargs = {field: doc[field] for field in _TOP_LEVEL_KWARG_FIELDS}
    kwargs["symbol"] = doc["symbol"]
    kwargs["date_from"] = datetime.strptime(doc["date_from"], "%Y-%m-%d")
    kwargs["date_to"] = datetime.strptime(doc["date_to"], "%Y-%m-%d")
    kwargs["catalog_dir"] = catalog_dir
    kwargs["active_fields"] = tuple(doc["active_fields"])

    baseline_overrides = doc.get("baseline_overrides")
    if baseline_overrides:
        baseline = SupervisorConfig(symbol=doc["symbol"], timeframe=doc["timeframe"])
        for field_name, value in baseline_overrides.items():
            setattr(baseline, field_name, value)
        kwargs["baseline"] = baseline
    else:
        kwargs["baseline"] = None

    kwargs.update(doc.get("recipe", DEFAULT_RECIPE))
    return kwargs
