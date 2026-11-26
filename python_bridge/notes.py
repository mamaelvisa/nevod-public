# -*- coding: utf-8 -*-
"""Private per-card notes (ROADMAP.md "T. Personal notes").

DESIGN INVARIANT - READ BEFORE TOUCHING THIS FILE: this module is
deliberately LOCAL-ONLY and deliberately NOT wired into the shared catalog
machinery. It must never import from catalog/store.py (RunCatalog),
catalog/hashing.py (dedup), or catalog/freshness.py (staleness tracking),
and must never write into a shared catalog directory (run_catalog/ or a
registry.sqlite3). None of that applies here - a note is private to the
machine/user that wrote it, not a field the shared catalog query returns,
not something that syncs. It only ever needs a run_id STRING as a key,
never a live RunCatalog object. If a future change wants notes visible in
the catalog browser (ROADMAP.md O1), that is a CLIENT-SIDE JOIN done by the
browser (look up a run_id in this store after the catalog query returns),
not a reason to merge this module into catalog/ - re-read ROADMAP.md's T2
reasoning before "helpfully" doing that.

Storage: a single flat JSON file, {run_id: {text, created_at, updated_at}}.
Deliberately not SQLite/one-file-per-note - the stated scale is a human
jotting occasional notes on cards they're looking at, not a database of
thousands of rows; a flat dict is trivially readable/greppable/diffable by
a human, and atomic dict-rewrite is cheap at this scale. Default location
mirrors provenance.py's _IDENTITY_PATH precedent (a local-only file at the
repo root, gitignored, never synced): notes.json next to
worker_identity.json. Same crash-safety idiom used there and in
catalog/store.py::_write_doc() - write to a pid-suffixed temp file, then
os.replace() (atomic on both POSIX and Windows), so a crash mid-write never
leaves notes.json truncated or half-written.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_NOTES_PATH = os.path.join(_ROOT, "notes.json")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(path: str) -> dict:
    """Raw {run_id: {text, created_at, updated_at}} dict, {} if the file
    doesn't exist yet (first use - nothing to load, not an error)."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save(path: str, notes: dict) -> None:
    """Atomic write: temp file + os.replace(), same idiom as
    provenance.py::load_worker_identity() and catalog/store.py::_write_doc()
    - a crash or power loss mid-write leaves the old notes.json intact,
    never a half-written/corrupt one."""
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(notes, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def add_note(run_id: str, text: str, path: str = DEFAULT_NOTES_PATH) -> dict:
    """Attaches/overwrites the note for run_id. If a note already exists,
    created_at is preserved and only updated_at moves - same "first write
    creates, later writes just touch the timestamp" shape as a normal
    edit-in-place note-taking tool. Returns the note record."""
    notes = _load(path)
    now = _now()
    existing = notes.get(run_id)
    record = {
        "text": text,
        "created_at": existing["created_at"] if existing else now,
        "updated_at": now,
    }
    notes[run_id] = record
    _save(path, notes)
    return record


# update_note is an alias for add_note - both are "set the note text for
# this run_id", the only difference is caller intent, not behavior. Kept as
# two names because the CLI/tests read more clearly as add vs. update.
update_note = add_note


def get_note(run_id: str, path: str = DEFAULT_NOTES_PATH) -> dict | None:
    """The note record for run_id, or None if there isn't one."""
    return _load(path).get(run_id)


def delete_note(run_id: str, path: str = DEFAULT_NOTES_PATH) -> bool:
    """Removes the note for run_id if present. Returns whether anything was
    actually deleted (False for a no-op delete of a run_id with no note)."""
    notes = _load(path)
    if run_id not in notes:
        return False
    del notes[run_id]
    _save(path, notes)
    return True


def list_notes(path: str = DEFAULT_NOTES_PATH) -> dict:
    """The full {run_id: {text, created_at, updated_at}} store."""
    return _load(path)


def export_notes(dest_path: str, path: str = DEFAULT_NOTES_PATH) -> int:
    """T3 backup/import affordance: dumps the whole local store to
    dest_path as a portable JSON file (same shape as notes.json itself -
    the export format IS the storage format, nothing to translate). An
    explicit function/CLI verb rather than "just copy notes.json yourself",
    per ROADMAP.md's ask for a deliberate affordance. Returns the number of
    notes exported."""
    notes = _load(path)
    _save(dest_path, notes)
    return len(notes)


def import_notes(src_path: str, path: str = DEFAULT_NOTES_PATH) -> dict:
    """Merges an exported file's notes into the local store.

    Conflict policy when the same run_id has a note on both sides:
    NEWEST updated_at WINS, whole record replaced (not field-merged) - this
    matches "restoring a backup after editing on two machines" better than
    an unconditional "imported always wins" (which would silently regress
    an update made locally after the export was taken) or an unconditional
    "local always wins" (which would silently discard a genuinely newer
    import, e.g. restoring onto a fresh machine with no local notes yet).
    Nothing is ever silently dropped: a run_id present in only one side is
    kept as-is; a genuine tie (identical updated_at) keeps the local copy.

    Returns {"added": n, "updated": n, "kept_local": n} - counts for what
    happened to each run_id present in the imported file, so a human doing
    a backup restore gets visibility into what changed.
    """
    local = _load(path)
    imported = _load(src_path)

    added = updated = kept_local = 0
    for run_id, incoming in imported.items():
        current = local.get(run_id)
        if current is None:
            local[run_id] = incoming
            added += 1
        elif incoming.get("updated_at", "") > current.get("updated_at", ""):
            local[run_id] = incoming
            updated += 1
        else:
            kept_local += 1

    _save(path, local)
    return {"added": added, "updated": updated, "kept_local": kept_local}
