# -*- coding: utf-8 -*-
"""T1-T3 - private per-card notes (ROADMAP.md "T. Personal notes").
Local-only JSON store, atomic writes - same small tmp_path-based pattern as
test_worker_identity.py, no mocking."""

import json

from python_bridge import notes as N


def test_add_and_get_note(tmp_path):
    path = str(tmp_path / "notes.json")
    record = N.add_note("run123", "worth re-testing with wider SO", path=path)
    assert record["text"] == "worth re-testing with wider SO"
    assert record["created_at"] == record["updated_at"]

    fetched = N.get_note("run123", path=path)
    assert fetched == record


def test_get_note_missing_returns_none(tmp_path):
    path = str(tmp_path / "notes.json")
    assert N.get_note("nope", path=path) is None


def test_update_note_preserves_created_at(tmp_path):
    path = str(tmp_path / "notes.json")
    first = N.add_note("run1", "first draft", path=path)
    second = N.update_note("run1", "revised text", path=path)
    assert second["created_at"] == first["created_at"]
    assert second["text"] == "revised text"
    # updated_at may tie with created_at at second resolution, but text changed
    assert N.get_note("run1", path=path)["text"] == "revised text"


def test_delete_note(tmp_path):
    path = str(tmp_path / "notes.json")
    N.add_note("run1", "text", path=path)
    assert N.delete_note("run1", path=path) is True
    assert N.get_note("run1", path=path) is None
    assert N.delete_note("run1", path=path) is False  # no-op, already gone


def test_list_notes(tmp_path):
    path = str(tmp_path / "notes.json")
    N.add_note("run1", "a", path=path)
    N.add_note("run2", "b", path=path)
    all_notes = N.list_notes(path=path)
    assert set(all_notes) == {"run1", "run2"}
    assert all_notes["run1"]["text"] == "a"


def test_store_is_plain_json_on_disk(tmp_path):
    path = str(tmp_path / "notes.json")
    N.add_note("run1", "hello", path=path)
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    assert raw["run1"]["text"] == "hello"


def test_atomic_write_leaves_no_tmp_file_behind(tmp_path):
    path = str(tmp_path / "notes.json")
    N.add_note("run1", "hello", path=path)
    leftovers = [p for p in tmp_path.iterdir() if p.name != "notes.json"]
    assert leftovers == []


def test_local_store_never_touches_catalog_machinery():
    """T2: this module must not import catalog/store.py, catalog/hashing.py,
    or catalog/freshness.py - a note only ever needs a run_id string.
    Checks actual import lines (not the whole source, which legitimately
    mentions RunCatalog/catalog.store in prose while documenting T2)."""
    import inspect
    import_lines = [
        line.strip() for line in inspect.getsource(N).splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    assert not any("catalog" in line for line in import_lines)


def test_export_notes_dumps_full_store(tmp_path):
    path = str(tmp_path / "notes.json")
    dest = str(tmp_path / "backup.json")
    N.add_note("run1", "a", path=path)
    N.add_note("run2", "b", path=path)

    count = N.export_notes(dest, path=path)
    assert count == 2

    with open(dest, encoding="utf-8") as f:
        exported = json.load(f)
    assert set(exported) == {"run1", "run2"}


def test_import_notes_adds_new_run_ids(tmp_path):
    local_path = str(tmp_path / "notes.json")
    import_path = str(tmp_path / "import.json")
    N.add_note("run1", "local note", path=local_path)
    N.add_note("run2", "imported note", path=import_path)

    result = N.import_notes(import_path, path=local_path)
    assert result == {"added": 1, "updated": 0, "kept_local": 0}
    all_notes = N.list_notes(path=local_path)
    assert all_notes["run1"]["text"] == "local note"
    assert all_notes["run2"]["text"] == "imported note"


def test_import_notes_newest_wins_on_conflict(tmp_path):
    local_path = str(tmp_path / "notes.json")
    import_path = str(tmp_path / "import.json")

    N.add_note("run1", "older local text", path=local_path)
    local_notes = N.list_notes(path=local_path)
    local_notes["run1"]["updated_at"] = "2020-01-01T00:00:00+00:00"
    with open(local_path, "w", encoding="utf-8") as f:
        json.dump(local_notes, f)

    N.add_note("run1", "newer imported text", path=import_path)
    imported_notes = N.list_notes(path=import_path)
    imported_notes["run1"]["updated_at"] = "2030-01-01T00:00:00+00:00"
    with open(import_path, "w", encoding="utf-8") as f:
        json.dump(imported_notes, f)

    result = N.import_notes(import_path, path=local_path)
    assert result == {"added": 0, "updated": 1, "kept_local": 0}
    assert N.get_note("run1", path=local_path)["text"] == "newer imported text"


def test_import_notes_keeps_local_when_local_is_newer(tmp_path):
    local_path = str(tmp_path / "notes.json")
    import_path = str(tmp_path / "import.json")

    N.add_note("run1", "newer local text", path=local_path)
    local_notes = N.list_notes(path=local_path)
    local_notes["run1"]["updated_at"] = "2030-01-01T00:00:00+00:00"
    with open(local_path, "w", encoding="utf-8") as f:
        json.dump(local_notes, f)

    N.add_note("run1", "older imported text", path=import_path)
    imported_notes = N.list_notes(path=import_path)
    imported_notes["run1"]["updated_at"] = "2020-01-01T00:00:00+00:00"
    with open(import_path, "w", encoding="utf-8") as f:
        json.dump(imported_notes, f)

    result = N.import_notes(import_path, path=local_path)
    assert result == {"added": 0, "updated": 0, "kept_local": 1}
    assert N.get_note("run1", path=local_path)["text"] == "newer local text"


def test_import_notes_does_not_drop_local_only_run_ids(tmp_path):
    local_path = str(tmp_path / "notes.json")
    import_path = str(tmp_path / "import.json")
    N.add_note("run1", "only local", path=local_path)
    N.add_note("run2", "only imported", path=import_path)

    N.import_notes(import_path, path=local_path)
    all_notes = N.list_notes(path=local_path)
    assert "run1" in all_notes and "run2" in all_notes


def test_export_then_import_roundtrip_on_fresh_store(tmp_path):
    src_path = str(tmp_path / "notes.json")
    backup_path = str(tmp_path / "backup.json")
    fresh_path = str(tmp_path / "fresh_notes.json")

    N.add_note("run1", "a", path=src_path)
    N.add_note("run2", "b", path=src_path)
    N.export_notes(backup_path, path=src_path)

    result = N.import_notes(backup_path, path=fresh_path)
    assert result == {"added": 2, "updated": 0, "kept_local": 0}
    assert N.list_notes(path=fresh_path) == N.list_notes(path=src_path)
