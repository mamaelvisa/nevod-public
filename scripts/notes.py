# -*- coding: utf-8 -*-
"""T1-T3 - private per-card notes CLI (ROADMAP.md "T. Personal notes").

Thin wrapper over python_bridge/notes.py - LOCAL-ONLY, not part of the
shared catalog (see that module's docstring for the design invariant).
No logic here, all of it lives in the library (project convention, see
scripts/audit_unfinished.py).

Usage:
    python scripts/notes.py add <run_id> <text>
    python scripts/notes.py show <run_id>
    python scripts/notes.py list
    python scripts/notes.py delete <run_id>
    python scripts/notes.py export <path>
    python scripts/notes.py import <path>

All verbs accept --path to point at a non-default notes.json (default:
python_bridge.notes.DEFAULT_NOTES_PATH, next to worker_identity.json at
the repo root).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import notes as N  # noqa: E402


def _cmd_add(args: argparse.Namespace) -> None:
    record = N.add_note(args.run_id, args.text, path=args.path)
    print(f"note saved for {args.run_id} (updated_at={record['updated_at']})")


def _cmd_show(args: argparse.Namespace) -> None:
    record = N.get_note(args.run_id, path=args.path)
    if record is None:
        print(f"no note for {args.run_id}")
        return
    print(f"run_id:     {args.run_id}")
    print(f"created_at: {record['created_at']}")
    print(f"updated_at: {record['updated_at']}")
    print(f"text:       {record['text']}")


def _cmd_list(args: argparse.Namespace) -> None:
    all_notes = N.list_notes(path=args.path)
    if not all_notes:
        print("no notes")
        return
    for run_id, record in sorted(all_notes.items()):
        preview = record["text"].splitlines()[0][:80] if record["text"] else ""
        print(f"{run_id}  ({record['updated_at']})  {preview}")


def _cmd_delete(args: argparse.Namespace) -> None:
    removed = N.delete_note(args.run_id, path=args.path)
    print(f"deleted note for {args.run_id}" if removed else f"no note for {args.run_id}")


def _cmd_export(args: argparse.Namespace) -> None:
    count = N.export_notes(args.dest_path, path=args.path)
    print(f"exported {count} note(s) to {args.dest_path}")


def _cmd_import(args: argparse.Namespace) -> None:
    result = N.import_notes(args.src_path, path=args.path)
    print(f"imported from {args.src_path}: "
          f"{result['added']} added, {result['updated']} updated, "
          f"{result['kept_local']} kept local (newer or tied locally)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--path", default=N.DEFAULT_NOTES_PATH,
                     help="notes.json location (default: %(default)s)")
    sub = ap.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="attach/overwrite a note for a run_id")
    p_add.add_argument("run_id")
    p_add.add_argument("text")
    p_add.set_defaults(func=_cmd_add)

    p_show = sub.add_parser("show", help="print the note for a run_id")
    p_show.add_argument("run_id")
    p_show.set_defaults(func=_cmd_show)

    p_list = sub.add_parser("list", help="list all notes (run_id, updated_at, preview)")
    p_list.set_defaults(func=_cmd_list)

    p_delete = sub.add_parser("delete", help="delete the note for a run_id")
    p_delete.add_argument("run_id")
    p_delete.set_defaults(func=_cmd_delete)

    p_export = sub.add_parser("export", help="dump all notes to a portable JSON file")
    p_export.add_argument("dest_path")
    p_export.set_defaults(func=_cmd_export)

    p_import = sub.add_parser("import", help="merge an exported file's notes into the local store")
    p_import.add_argument("src_path")
    p_import.set_defaults(func=_cmd_import)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
