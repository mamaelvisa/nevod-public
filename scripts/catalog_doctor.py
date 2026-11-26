# -*- coding: utf-8 -*-
"""Catalog doctor — finds cards a crash left unreadable (2026-08-05, after
a blackout mid-session; the manual scan that found them is this tool now).

A torn card is SILENT POISON in a resumable catalog: the dispatcher skips
a key whose card file exists, so a 0-byte card means that trial is missing
from the campaign forever while the run looks complete. tick_doctor covers
tick data; this covers run_catalog.

  python -X utf8 scripts/catalog_doctor.py                    # scan all
  python -X utf8 scripts/catalog_doctor.py --catalog XAU_PHASE1B
  python -X utf8 scripts/catalog_doctor.py --quarantine       # rename bad
                                                              # -> *.corrupt-<date>

Quarantine (not delete): the file may still hold forensic value, and a
renamed card is no longer mistaken for a finished trial, so a re-run
fills the hole.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
CATALOG_ROOT = os.path.join(ROOT, "run_catalog")


def scan(catalog: str | None) -> list[tuple[str, str, int]]:
    base = os.path.join(CATALOG_ROOT, catalog) if catalog else CATALOG_ROOT
    bad = []
    n = 0
    for path in list(glob.iglob(os.path.join(base, "**", "*.json"), recursive=True)) + \
            list(glob.iglob(os.path.join(base, "**", "*.json.gz"), recursive=True)):
        if ".corrupt-" in path:
            continue
        n += 1
        try:
            cardfile.read_json(path)
        except Exception as e:  # noqa: BLE001 - any unreadable card counts
            bad.append((path, type(e).__name__, os.path.getsize(path)))
    print(f"[doctor] scanned {n} cards under {os.path.basename(base) or 'run_catalog'}; "
          f"unreadable: {len(bad)}", flush=True)
    return bad


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--catalog", help="limit to one run_catalog subdirectory")
    ap.add_argument("--quarantine", action="store_true",
                    help="rename unreadable cards to *.corrupt-<today>")
    args = ap.parse_args()

    bad = scan(args.catalog)
    stamp = date.today().isoformat()
    for path, err, size in bad:
        rel = os.path.relpath(path, CATALOG_ROOT)
        print(f"  {rel}  ({err}, {size}B)")
        if args.quarantine:
            os.replace(path, f"{path}.corrupt-{stamp}")
    if bad and args.quarantine:
        print(f"[doctor] quarantined {len(bad)} card(s) -> *.corrupt-{stamp}; "
              f"re-run those keys to refill the holes", flush=True)
    elif bad:
        print("[doctor] run with --quarantine to move them aside", flush=True)
    sys.exit(1 if bad and not args.quarantine else 0)


if __name__ == "__main__":
    main()
