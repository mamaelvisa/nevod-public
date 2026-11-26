"""Hypothesis registry (ROADMAP.md A2, Phase 1 core - no L1/L2 dashboard/
voting here, that's a later, separate layer): a catalog entity for a
research question ("does ADX gating help XAUUSD") that is tracked
independently of any single run, gets zero or more run_ids linked to it as
evidence, and eventually closes with a free-text verdict. Answers the
project's original spec question ("какие гипотезы закрыты, покажи
результаты" - TESTER_CONCEPT §3 A2) via query_by_status("closed").

Deliberately a SEPARATE class from RunCatalog (store.py), not a shoehorned
extra method on it: a hypothesis has no test_runs/scores/param_hash - its
own shape (title, status, linked_run_ids, verdict) doesn't fit
create_run()'s run-specific fields. It DOES reuse every convention
RunCatalog already established, because store.py's "kind" discriminator
(added 2026-07-12 specifically for this) exists so a second document kind
can share the same catalog without every reader needing an audit:
- JSON documents are the source of truth, one human-readable file per
  hypothesis (mirrors store.py's "картотека" filenames);
- every document is sealed via provenance.seal() before being written, so
  it gets the same worker{nick, worker_id}/checksum/hmac/seal_history
  block every run card gets - a hypothesis has exactly ONE implicit local
  owner (whoever's worker_identity.json sealed it first), no separate
  author field, no voting/roles (that's Phase 2, L-series);
- a SQLite table mirrors the JSON's summary fields for fast bulk queries,
  same spirit as store.py's "runs" table - rebuildable from the JSON files
  if ever lost, JSON stays authoritative.

Schema (JSON document, schema_version 1):
{
  "schema_version": 1,
  "kind": "hypothesis",
  "hypothesis_id": "a1b2c3d4",
  "title": "does ADX gating help XAUUSD",
  "description": "free text - what's being tested and why",
  "status": "open" | "closed",
  "created_at": "2026-07-12T12:00:00+00:00",
  "closed_at": null,                # set on close_hypothesis()
  "linked_run_ids": ["a1b2c3d4", ...],   # run_ids from RunCatalog, evidence for/against
  "verdict": null,                  # free text, filled in on close, null while open
  "blacklists": [
    {"param_hash": "...", "reason": "blew the account under stress", "added_at": "..."}
  ]
}

Blacklist mechanism (TESTER_CONCEPT §3 A2: "a set blacklist with
override"): a hypothesis that found a config (identified by param_hash -
"this exact config", see hashing.py) harmful can record that on itself.
check_blacklist() gives VISIBILITY ("is this param_hash blacklisted, and
by which hypothesis") - it does not enforce anything. Enforcement is
deliberately not built here: "override" just means the caller SEES the
blacklist entry (hypothesis_id + reason) and proceeds anyway if they judge
it's warranted (e.g. testing under a different symbol/period where the
same config might not be harmful). A hard block would take that judgment
call away from the caller, which the original spec's wording ("with
override") argues against.

Same registry.sqlite3 file as RunCatalog (same root_dir - "the same
catalog directory" the kind discriminator was built for), new tables
alongside "runs"/"test_runs" rather than a second database file. Each
class opens its own sqlite3 connection to that file; CREATE TABLE IF NOT
EXISTS makes table creation order-independent regardless of which class
touches the file first.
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

from ..provenance import seal

HYPOTHESIS_SCHEMA_VERSION = 1

_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS hypotheses (
    hypothesis_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    closed_at TEXT,
    file_path TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_hypotheses_status ON hypotheses(status);

CREATE TABLE IF NOT EXISTS hypothesis_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id TEXT NOT NULL REFERENCES hypotheses(hypothesis_id),
    run_id TEXT NOT NULL,
    linked_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_hypothesis_runs_hid ON hypothesis_runs(hypothesis_id);
CREATE INDEX IF NOT EXISTS idx_hypothesis_runs_run_id ON hypothesis_runs(run_id);

CREATE TABLE IF NOT EXISTS hypothesis_blacklist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id TEXT NOT NULL REFERENCES hypotheses(hypothesis_id),
    param_hash TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_hypothesis_blacklist_param_hash ON hypothesis_blacklist(param_hash);
"""

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def _safe(s: str) -> str:
    return _FILENAME_UNSAFE.sub("_", s)


class HypothesisRegistry:
    """Thread-safe (own lock, same reasoning as RunCatalog - see store.py's
    class docstring): a campaign or CLI session may create/link/close
    hypotheses from more than one thread. Not process-safe beyond what
    SQLite itself provides for concurrent writers to one file."""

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

    def create_hypothesis(self, title: str, description: str = "") -> str:
        """title: short label (e.g. "does ADX gating help XAUUSD").
        description: free text - the actual research question, background,
        anything worth recording. Returns the new hypothesis_id."""
        with self._lock:
            hypothesis_id = uuid.uuid4().hex[:8]
            while self._get_row(hypothesis_id) is not None:  # astronomically unlikely, cheap to guard
                hypothesis_id = uuid.uuid4().hex[:8]

            created_at = datetime.now(timezone.utc).isoformat()
            doc = {
                "schema_version": HYPOTHESIS_SCHEMA_VERSION,
                "kind": "hypothesis",
                "hypothesis_id": hypothesis_id,
                "title": title,
                "description": description,
                "status": "open",
                "created_at": created_at,
                "closed_at": None,
                "linked_run_ids": [],
                "verdict": None,
                "blacklists": [],
            }
            file_path = self._write_doc(hypothesis_id, doc)

            self._conn.execute(
                "INSERT INTO hypotheses (hypothesis_id, title, status, created_at, closed_at, file_path) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (hypothesis_id, title, "open", created_at, None, file_path),
            )
            self._conn.commit()
            return hypothesis_id

    def link_run(self, hypothesis_id: str, run_id: str) -> None:
        """Records that run_id (a RunCatalog run) is evidence for/against
        hypothesis_id. Idempotent - linking the same run_id twice is a
        no-op on the JSON list, though each call still gets its own
        hypothesis_runs row (an audit trail of when each link was made, not
        just the current set)."""
        with self._lock:
            doc = self._read_doc(hypothesis_id)
            linked_at = datetime.now(timezone.utc).isoformat()
            if run_id not in doc["linked_run_ids"]:
                doc["linked_run_ids"].append(run_id)
                self._write_doc(hypothesis_id, doc, rename=False)

            self._conn.execute(
                "INSERT INTO hypothesis_runs (hypothesis_id, run_id, linked_at) VALUES (?, ?, ?)",
                (hypothesis_id, run_id, linked_at),
            )
            self._conn.commit()

    def close_hypothesis(self, hypothesis_id: str, verdict: str) -> None:
        """Marks the hypothesis closed with a free-text verdict (the
        answer to the research question, however the caller wants to
        phrase it - no fixed vocabulary). Re-closing an already-closed
        hypothesis is allowed (overwrites verdict/closed_at) rather than
        raising - correcting a verdict after the fact is a normal editorial
        action, not an error."""
        with self._lock:
            doc = self._read_doc(hypothesis_id)
            closed_at = datetime.now(timezone.utc).isoformat()
            doc["status"] = "closed"
            doc["closed_at"] = closed_at
            doc["verdict"] = verdict

            self._write_doc(hypothesis_id, doc, rename=True)

            self._conn.execute(
                "UPDATE hypotheses SET status = ?, closed_at = ? WHERE hypothesis_id = ?",
                ("closed", closed_at, hypothesis_id),
            )
            self._conn.commit()

    def blacklist_set(self, hypothesis_id: str, param_hash: str, reason: str = "") -> None:
        """Records that this hypothesis found param_hash (see hashing.py -
        "this exact config") harmful. Does not prevent the config from
        being reused elsewhere - see module docstring on why enforcement is
        deliberately out of scope; this only makes the fact visible via
        check_blacklist()."""
        with self._lock:
            doc = self._read_doc(hypothesis_id)
            added_at = datetime.now(timezone.utc).isoformat()
            entry = {"param_hash": param_hash, "reason": reason, "added_at": added_at}
            doc.setdefault("blacklists", []).append(entry)
            self._write_doc(hypothesis_id, doc, rename=False)

            self._conn.execute(
                "INSERT INTO hypothesis_blacklist (hypothesis_id, param_hash, reason, added_at) "
                "VALUES (?, ?, ?, ?)",
                (hypothesis_id, param_hash, reason, added_at),
            )
            self._conn.commit()

    # --- reading -------------------------------------------------------------

    def get_document(self, hypothesis_id: str) -> dict:
        with self._lock:
            return self._read_doc(hypothesis_id)

    def query_by_status(self, status: str) -> pd.DataFrame:
        """status: "open" | "closed". This is the direct answer to the
        original spec's "какие гипотезы закрыты, покажи результаты" -
        query_by_status("closed") gives the closed hypotheses; the caller
        reads each one's "verdict" (and "linked_run_ids" to pull the actual
        run results from RunCatalog) for the "покажи результаты" part."""
        with self._lock:
            return pd.read_sql_query(
                "SELECT * FROM hypotheses WHERE status = ?", self._conn, params=(status,)
            )

    def all_hypotheses(self) -> pd.DataFrame:
        with self._lock:
            return pd.read_sql_query("SELECT * FROM hypotheses", self._conn)

    def check_blacklist(self, param_hash: str) -> list[dict]:
        """Returns every blacklist entry recorded against param_hash,
        across all hypotheses (open or closed) - empty list means "not
        blacklisted, safe to proceed without an override decision". Each
        entry: {hypothesis_id, title, status, reason, added_at} - enough
        for the caller to judge whether the override is warranted (module
        docstring: this function is visibility only, not enforcement)."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT b.hypothesis_id, h.title, h.status, b.reason, b.added_at "
                "FROM hypothesis_blacklist b JOIN hypotheses h ON h.hypothesis_id = b.hypothesis_id "
                "WHERE b.param_hash = ? ORDER BY b.added_at",
                (param_hash,),
            )
            cols = ("hypothesis_id", "title", "status", "reason", "added_at")
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def rebuild_index(self) -> int:
        """Rebuilds the SQLite tables entirely from the JSON documents on
        disk - same rationale as RunCatalog.rebuild_index(): the documents
        are the source of truth, this index is just a cache. Only
        processes files whose "kind" is "hypothesis" (a shared directory
        may also hold "run" documents - store.py's rebuild_index() is the
        counterpart for those). Returns how many hypothesis documents were
        (re-)indexed."""
        with self._lock:
            self._conn.executescript(
                "DELETE FROM hypothesis_blacklist; DELETE FROM hypothesis_runs; DELETE FROM hypotheses;"
            )

            count = 0
            for name in cardfile.card_names(self.root_dir):
                path = os.path.join(self.root_dir, name)
                doc = cardfile.read_json(path)
                if doc.get("kind") != "hypothesis":
                    continue

                hid = doc["hypothesis_id"]
                self._conn.execute(
                    "INSERT INTO hypotheses (hypothesis_id, title, status, created_at, closed_at, file_path) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (hid, doc["title"], doc["status"], doc["created_at"], doc.get("closed_at"), path),
                )
                for run_id in doc.get("linked_run_ids", []):
                    self._conn.execute(
                        "INSERT INTO hypothesis_runs (hypothesis_id, run_id, linked_at) VALUES (?, ?, ?)",
                        (hid, run_id, doc["created_at"]),
                    )
                for entry in doc.get("blacklists", []):
                    self._conn.execute(
                        "INSERT INTO hypothesis_blacklist (hypothesis_id, param_hash, reason, added_at) "
                        "VALUES (?, ?, ?, ?)",
                        (hid, entry["param_hash"], entry.get("reason", ""), entry["added_at"]),
                    )
                count += 1

            self._conn.commit()
            return count

    # --- internal ------------------------------------------------------------

    def _get_row(self, hypothesis_id: str):
        cur = self._conn.execute(
            "SELECT hypothesis_id FROM hypotheses WHERE hypothesis_id = ?", (hypothesis_id,)
        )
        return cur.fetchone()

    def _current_file_path(self, hypothesis_id: str) -> str:
        cur = self._conn.execute(
            "SELECT file_path FROM hypotheses WHERE hypothesis_id = ?", (hypothesis_id,)
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError(f"unknown hypothesis_id {hypothesis_id!r}")
        return row[0]

    def _read_doc(self, hypothesis_id: str) -> dict:
        path = cardfile.resolve(self._current_file_path(hypothesis_id))
        if not os.path.exists(path):
            local = cardfile.resolve(os.path.join(self.root_dir, cardfile.plain_name(os.path.basename(path))))
            if os.path.exists(local):
                path = local
        return cardfile.read_json(path)

    def _filename_for(self, doc: dict) -> str:
        # "HYP" prefix keeps hypothesis cards visually distinct from run
        # cards (store.py's SYMBOL_score_score_score_DIR_id shape) when
        # browsing the shared catalog directory by eye.
        parts = ["HYP", doc["status"], doc["title"][:40], doc["hypothesis_id"]]
        return _safe("_".join(parts)) + ".json"

    def _write_doc(self, hypothesis_id: str, doc: dict, rename: bool = True) -> str:
        new_name = self._filename_for(doc)
        new_path = os.path.join(self.root_dir, new_name)

        old_row = self._get_row(hypothesis_id)
        if old_row is not None and rename:
            old_path = cardfile.resolve(self._current_file_path(hypothesis_id))
            if old_path != new_path and os.path.exists(old_path):
                os.remove(old_path)

        with open(new_path, "w", encoding="utf-8") as f:
            json.dump(seal(doc), f, indent=2, ensure_ascii=False)

        if old_row is not None:
            self._conn.execute(
                "UPDATE hypotheses SET file_path = ? WHERE hypothesis_id = ?", (new_path, hypothesis_id)
            )
            self._conn.commit()

        return new_path
