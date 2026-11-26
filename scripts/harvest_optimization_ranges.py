# -*- coding: utf-8 -*-
"""Harvests real author-vetted optimization ranges from the .set library
(2026-07-11, user request - expanding the optimizer's search space): MT5's
Strategy Tester writes an optional genetic-optimization suffix on every
Tester-saved input line, `Field=value||start||step||stop||Y_or_N` - 32 of the
99 real .set files under sets/ carry this. These are ranges the ORIGINAL
AUTHOR actually armed (or at least configured) in a real optimization run,
not a guess - the same spirit as the 2026-07-10 SEARCH_BANDS/LADDER_BANDS
calibration (99-community-set scan), but grounded in explicit author-chosen
bounds instead of just the spread of shipped static values.

parse_set_file() in set_converter.py DISCARDS the `||` suffix on purpose
(`value.split("||")[0]` - trading code only ever wants the base value), so
this script re-reads the raw files itself, reusing set_converter's field-name
maps (_SIDE_FIELDS/_SIDE_ENUM_FIELDS/_GLOBAL_FIELDS/_GUARD_FIELDS) and MT4
optimizer-suffix filter to translate EA input names -> EngineSettings/
AccountGuards field names and to skip non-Setka .set files sitting in the
same folder tree (files with zero recognized keys - a different EA's preset).

Both Y- and N-flagged ranges are aggregated (MT5 records the range boundary
in the file regardless of whether that specific saved run had the field
armed) - broader, still author-chosen, evidence.

This script only PRINTS a ready-to-paste report; it does not edit config.py
itself (hand-incorporating harvested numbers alongside a citation, like
SEARCH_BANDS/LADDER_BANDS already are, keeps the bounds auditable instead of
silently regenerated).

Usage:
    python scripts/harvest_optimization_ranges.py
"""
from __future__ import annotations

import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.set_converter import (  # noqa: E402
    _GLOBAL_FIELDS, _GUARD_FIELDS, _MT4_OPT_SUFFIX, _SIDE_ENUM_FIELDS, _SIDE_FIELDS,
)

SETS_DIR = os.path.join(ROOT, "sets")

_RANGE_SUFFIX = re.compile(r"^(.*?)\|\|([-\d.]+)\|\|([-\d.]+)\|\|([-\d.]+)\|\|([YN])$")

# EA input name (no S_/B_ prefix) -> EngineSettings/AccountGuards field, for
# recognizing a genuine Setka key regardless of which side it's on.
_KNOWN_FIELD_NAMES = set(_SIDE_FIELDS) | set(_SIDE_ENUM_FIELDS) | set(_GLOBAL_FIELDS) | set(_GUARD_FIELDS)


def _strip_side(key: str) -> tuple[str, str | None]:
    """('S_GridStep', 'sell')/('B_GridStep','buy')/('GapControl', None)."""
    if key.startswith("S_"):
        return key[2:], "sell"
    if key.startswith("B_"):
        return key[2:], "buy"
    return key, None


def _decode(path: str) -> str:
    with open(path, "rb") as f:
        blob = f.read()
    if blob[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return blob.decode("utf-16")
    try:
        text = blob.decode("utf-8")
        if "�" in text:
            raise UnicodeDecodeError("utf-8", blob, 0, 1, "replacement chars")
        return text
    except UnicodeDecodeError:
        return blob.decode("cp1251", errors="replace")


def harvest_file(path: str) -> dict[str, list[tuple[float, float, str]]]:
    """field_name -> [(lo, hi, 'Y'|'N'), ...] for every recognized Setka
    field this file carries a ||-range for. Empty dict if the file has NO
    recognized Setka keys at all (a different EA's preset in the same
    folder tree)."""
    try:
        text = _decode(path)
    except OSError:
        return {}

    found_any_known_key = False
    ranges: dict[str, list[tuple[float, float, str]]] = defaultdict(list)

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if _MT4_OPT_SUFFIX.search(key):
            continue

        bare, _side = _strip_side(key)
        if bare in _KNOWN_FIELD_NAMES:
            found_any_known_key = True

        m = _RANGE_SUFFIX.match(value.strip())
        if not m or bare not in _KNOWN_FIELD_NAMES:
            continue
        _base, start, _step, stop, flag = m.groups()
        try:
            lo, hi = float(start), float(stop)
        except ValueError:
            continue
        lo, hi = min(lo, hi), max(lo, hi)
        ranges[bare].append((lo, hi, flag))

    return ranges if found_any_known_key else {}


def aggregate_all(sets_dir: str = SETS_DIR) -> tuple[dict[str, list[tuple[float, float, str]]], int, int]:
    """Walks sets_dir and merges every file's harvest_file() output - the
    same aggregation main() prints a report from, factored out (2026-07-12,
    I1 meta-optimization design) so python_bridge/staged_search.py can reuse
    the REAL n_armed(Y)/n_obs counts as a field-importance proxy without
    re-implementing the file walk or shelling out to this script. Returns
    (aggregated, files_scanned, files_with_ranges)."""
    aggregated: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    files_with_ranges = 0
    files_scanned = 0

    for dirpath, _dirs, filenames in os.walk(sets_dir):
        for name in filenames:
            if not name.lower().endswith(".set"):
                continue
            files_scanned += 1
            path = os.path.join(dirpath, name)
            per_file = harvest_file(path)
            if per_file:
                files_with_ranges += 1
                for field, obs in per_file.items():
                    aggregated[field].extend(obs)

    return aggregated, files_scanned, files_with_ranges


def main() -> None:
    aggregated, files_scanned, files_with_ranges = aggregate_all()

    print(f"scanned {files_scanned} .set files, {files_with_ranges} carried ||-optimization ranges\n")

    if not aggregated:
        print("no optimization ranges found")
        return

    print(f"{'field':32} {'lo':>10} {'hi':>10} {'n_obs':>6} {'n_armed(Y)':>10}")
    result: dict[str, tuple[float, float]] = {}
    for field in sorted(aggregated):
        obs = aggregated[field]
        lo = min(o[0] for o in obs)
        hi = max(o[1] for o in obs)
        armed = sum(1 for o in obs if o[2] == "Y")
        result[field] = (lo, hi)
        print(f"{field:32} {lo:>10.4g} {hi:>10.4g} {len(obs):>6} {armed:>10}")

    print("\n--- ready-to-paste dict literal ---\n")
    print("AUTHOR_RANGES: dict[str, tuple[float, float]] = {")
    for field in sorted(result):
        lo, hi = result[field]
        print(f'    "{field}": ({lo:g}, {hi:g}),')
    print("}")


if __name__ == "__main__":
    main()
