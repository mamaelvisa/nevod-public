# -*- coding: utf-8 -*-
"""Basket registry (B-series continuation, 2026-07-16): a persisted, named
set of catalog run_ids - one leg per run_id's symbol, matching the
one-run-id-per-symbol convention every basket-consuming script already
enforces (scripts/build_basket_report.py, scripts/reoptimize_black_sheep.py's
own _config_from_document() loops). Before this module, "a basket" existed
only implicitly - a list of run_ids passed straight into a function call,
reconstructed by hand every time (see those two scripts' own CLI argument:
`run_ids: nargs="+"`). BasketRegistry makes that list a first-class,
saveable, browsable catalog card, the same treatment scenarios.py gave
"how a hypothesis gets tested" and hypotheses.py gave "a research question".

A FOURTH instance of the exact same store.py (RunCatalog) / hypotheses.py
(HypothesisRegistry) / scenarios.py (ScenarioRegistry) pattern, per store.py's
"kind" discriminator - see those modules' own docstrings for the shared
convention (JSON documents are the source of truth, sealed via
provenance.seal() before writing; a SQLite table in the SAME registry.sqlite3
file mirrors the summary fields; rebuild_index() reconstructs the table from
the JSON files alone).

Schema (JSON document, schema_version 1):
{
  "schema_version": 1,
  "kind": "basket",
  "basket_id": "a1b2c3d4",
  "name": "EURUSD+XAUUSD burn-in basket",
  "created_at": "2026-07-16T12:00:00+00:00",
  "updated_at": null,
  "legs": [
    {"run_id": "...", "symbol": "EURUSD", "direction": "BS"},
    {"run_id": "...", "symbol": "XAUUSD", "direction": "B"}
  ],
  "last_analysis": null,           # see save_analysis() below
  "reopt_history": []              # see save_reopt_result() below - a
                                    # basket can be re-opt'd more than once
}

Legs are snapshotted (symbol/direction copied out of the catalog document)
AT CREATION TIME, not re-read live on every get_basket() - same "portable,
shareable spec" reasoning scenarios.py's own module docstring gives: a
basket document should describe what was tested, unaffected by the target
run_id's card later being edited/promoted/deleted elsewhere. The run_id
itself stays the live link for anyone who wants the current config.

last_analysis: the result of the most recent basket_seismo.py::
basket_leave_one_out() run over this basket's legs (python_bridge/manager/
task_types.py's "basket_analyze" ticket type, scripts/basket_analyze.py) -
{"computed_at", "full_seismo_score", "legs": [{"run_id", "symbol",
"seismo_score", "improvement", "harmful"}, ...], "worst_leg_run_id",
"dd_correlation"}. Overwritten wholesale on every analyze run (only the
LATEST leave-one-out result is kept as "current" - reopt_history below is
the append-only audit trail, this field is not).

reopt_history: APPENDED to (never overwritten) - one entry per targeted
black-sheep re-optimization run (black_sheep_reopt.py::
reoptimize_black_sheep(), "basket_reopt" ticket type / scripts/
basket_reopt.py), each {"leg_run_id", "computed_at", "result": {...}} - a
basket can be re-opt'd more than once (a different leg, or the same leg
again after other legs changed), same "accumulates history, never
overwrites" convention as store.py's own test_runs list.

Why a script writes these fields directly rather than manager/daemon.py
doing it after the subprocess exits: daemon.py's dispatch loop
(_reap()) is a plain exit-code -> done/failed switch with NO per-task-type
completion hook of any kind (confirmed by reading it - every ticket type
gets exactly the same generic handling). The one precedent for "a queued
script's own catalog write" in this codebase is scripts/complete_card.py
(calls RunCatalog.set_visibility() itself, in-process, before exiting) -
scripts/basket_analyze.py and scripts/basket_reopt.py follow that same
convention rather than inventing a daemon-side hook that doesn't exist
anywhere else yet.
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

from ..provenance import seal
from .store import RunCatalog

BASKET_SCHEMA_VERSION = 1

_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS baskets (
    basket_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT,
    file_path TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_baskets_name ON baskets(name);
"""

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def _safe(s: str) -> str:
    return _FILENAME_UNSAFE.sub("_", s)


class BasketRegistry:
    """Thread-safe (own lock, same reasoning as RunCatalog/HypothesisRegistry/
    ScenarioRegistry - see store.py's class docstring)."""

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

    def create_basket(self, name: str, run_ids: list[str]) -> str:
        """Validates every run_id against THIS SAME catalog directory
        (root_dir) before writing anything - a basket naming a nonexistent
        run_id would be silently useless the first time any leave-one-out/
        re-opt task tried to read it. Raises ValueError naming every
        missing run_id at once (not just the first one hit), so a
        multi-typo paste only needs one fix-and-retry round trip.

        Each leg is snapshotted as {"run_id", "symbol", "direction"} - see
        module docstring on why this is a copy, not a live reference.
        Returns the new basket_id."""
        if not run_ids:
            raise ValueError("create_basket needs at least one run_id")

        catalog = RunCatalog(self.root_dir)
        try:
            legs = []
            missing = []
            for run_id in run_ids:
                try:
                    doc = catalog.get_document(run_id)
                except KeyError:
                    missing.append(run_id)
                    continue
                legs.append({
                    "run_id": run_id,
                    "symbol": doc["symbol"],
                    "direction": doc["direction"],
                })
            if missing:
                raise ValueError(
                    f"create_basket: run_id(s) not found in catalog {self.root_dir!r}: "
                    f"{missing!r}")
        finally:
            catalog.close()

        with self._lock:
            basket_id = uuid.uuid4().hex[:8]
            while self._get_row(basket_id) is not None:  # astronomically unlikely, cheap to guard
                basket_id = uuid.uuid4().hex[:8]

            created_at = datetime.now(timezone.utc).isoformat()
            doc = {
                "schema_version": BASKET_SCHEMA_VERSION,
                "kind": "basket",
                "basket_id": basket_id,
                "name": name,
                "created_at": created_at,
                "updated_at": None,
                "legs": legs,
                "last_analysis": None,
                "reopt_history": [],
            }
            file_path = self._write_doc(basket_id, doc)

            self._conn.execute(
                "INSERT INTO baskets (basket_id, name, created_at, updated_at, file_path) "
                "VALUES (?, ?, ?, ?, ?)",
                (basket_id, name, created_at, None, file_path),
            )
            self._conn.commit()
            return basket_id

    def save_analysis(self, basket_id: str, analysis: dict) -> None:
        """Overwrites last_analysis wholesale with the given leave-one-out
        result (module docstring: only the latest run is kept as
        "current" - unlike reopt_history, this is not an accumulating
        list)."""
        with self._lock:
            doc = self._read_doc(basket_id)
            doc["last_analysis"] = analysis
            doc["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._write_doc(basket_id, doc, rename=False)
            self._touch_updated_at(basket_id, doc["updated_at"])

    def save_reopt_result(self, basket_id: str, leg_run_id: str | None, result: dict) -> None:
        """Appends one re-optimization outcome to reopt_history (module
        docstring: a basket can be re-opt'd more than once - never
        overwritten). leg_run_id: the leg that was targeted; may be
        recorded here even when the caller originally left it unspecified
        and auto-detection picked the black sheep (still worth keeping on
        the audit trail)."""
        with self._lock:
            doc = self._read_doc(basket_id)
            entry = {
                "leg_run_id": leg_run_id,
                "computed_at": datetime.now(timezone.utc).isoformat(),
                "result": result,
            }
            doc.setdefault("reopt_history", []).append(entry)
            doc["updated_at"] = entry["computed_at"]
            self._write_doc(basket_id, doc, rename=False)
            self._touch_updated_at(basket_id, doc["updated_at"])

    def delete_basket(self, basket_id: str) -> None:
        with self._lock:
            path = self._current_file_path(basket_id)
            if os.path.exists(path):
                os.remove(path)
            self._conn.execute("DELETE FROM baskets WHERE basket_id = ?", (basket_id,))
            self._conn.commit()

    # --- reading -------------------------------------------------------------

    def get_basket(self, basket_id: str) -> dict | None:
        """None (not a raised KeyError) for an unknown basket_id - unlike
        get_document() on the other three registries, this one is meant to
        back a GUI "does it exist" check directly (gui/server.py's basket
        routes 404 on None) without every caller needing a try/except."""
        with self._lock:
            if self._get_row(basket_id) is None:
                return None
            return self._read_doc(basket_id)

    def list_baskets(self) -> list[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT basket_id FROM baskets ORDER BY created_at")
            ids = [row[0] for row in cur.fetchall()]
        return [self.get_basket(bid) for bid in ids]

    def rebuild_index(self) -> int:
        """Same rationale as RunCatalog/HypothesisRegistry/ScenarioRegistry's
        own rebuild_index() - see those modules' docstrings. Only processes
        files whose "kind" is "basket" (a shared directory may also hold
        "run"/"hypothesis"/"scenario" documents). Returns how many basket
        documents were (re-)indexed."""
        with self._lock:
            self._conn.executescript("DELETE FROM baskets;")

            count = 0
            for entry_name in cardfile.card_names(self.root_dir):
                path = os.path.join(self.root_dir, entry_name)
                doc = cardfile.read_json(path)
                if doc.get("kind") != "basket":
                    continue

                bid = doc["basket_id"]
                self._conn.execute(
                    "INSERT INTO baskets (basket_id, name, created_at, updated_at, file_path) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (bid, doc["name"], doc["created_at"], doc.get("updated_at"), path),
                )
                count += 1

            self._conn.commit()
            return count

    # --- internal ------------------------------------------------------------

    def _get_row(self, basket_id: str):
        cur = self._conn.execute("SELECT basket_id FROM baskets WHERE basket_id = ?", (basket_id,))
        return cur.fetchone()

    def _current_file_path(self, basket_id: str) -> str:
        cur = self._conn.execute("SELECT file_path FROM baskets WHERE basket_id = ?", (basket_id,))
        row = cur.fetchone()
        if row is None:
            raise KeyError(f"unknown basket_id {basket_id!r}")
        return row[0]

    def _read_doc(self, basket_id: str) -> dict:
        path = cardfile.resolve(self._current_file_path(basket_id))
        if not os.path.exists(path):
            local = cardfile.resolve(os.path.join(self.root_dir, cardfile.plain_name(os.path.basename(path))))
            if os.path.exists(local):
                path = local
        return cardfile.read_json(path)

    def _filename_for(self, doc: dict) -> str:
        # "BSK" prefix keeps basket cards visually distinct from run/
        # hypothesis/scenario cards ("HYP"/"SCN") when browsing a shared
        # catalog directory by eye.
        parts = ["BSK", doc["name"][:40], doc["basket_id"]]
        return _safe("_".join(parts)) + ".json"

    def _write_doc(self, basket_id: str, doc: dict, rename: bool = True) -> str:
        new_name = self._filename_for(doc)
        new_path = os.path.join(self.root_dir, new_name)

        old_row = self._get_row(basket_id)
        if old_row is not None and rename:
            old_path = cardfile.resolve(self._current_file_path(basket_id))
            if old_path != new_path and os.path.exists(old_path):
                os.remove(old_path)

        with open(new_path, "w", encoding="utf-8") as f:
            json.dump(seal(doc), f, indent=2, ensure_ascii=False)

        if old_row is not None:
            self._conn.execute(
                "UPDATE baskets SET file_path = ? WHERE basket_id = ?", (new_path, basket_id)
            )
            self._conn.commit()

        return new_path

    def _touch_updated_at(self, basket_id: str, updated_at: str) -> None:
        self._conn.execute(
            "UPDATE baskets SET updated_at = ? WHERE basket_id = ?", (updated_at, basket_id)
        )
        self._conn.commit()
