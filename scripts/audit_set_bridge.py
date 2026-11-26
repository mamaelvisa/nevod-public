# -*- coding: utf-8 -*-
"""Audit set_bridge coverage over the whole .set library. The bridge's built-in
_assert_bridge_complete() fails loud on any .set field that does not survive the
SupervisorConfig round-trip (the silent-hardcoding class the user flagged after
the vol-filter bug). This walks sets/, bridges each, and reports which sets are
fully covered vs which use a field the bridge does not yet carry (and the exact
field names to add). A study may only dispatch sets that pass here.

  python -X utf8 scripts/audit_set_bridge.py
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.set_converter import convert_file
from python_bridge.set_bridge import config_dict_from_conversion


def main() -> None:
    sets = []
    for dp, _d, fs in os.walk(os.path.join(ROOT, "sets")):
        for f in fs:
            if f.lower().endswith(".set"):
                sets.append(os.path.join(dp, f))
    ok = incomplete = conv_err = 0
    unmapped: dict[str, int] = {}
    incomplete_sets: list[str] = []
    for p in sorted(sets):
        try:
            conv = convert_file(p, strict=False)
        except Exception:
            conv_err += 1
            continue
        try:
            config_dict_from_conversion(conv, "EURUSD")
            ok += 1
        except ValueError as e:
            incomplete += 1
            incomplete_sets.append(os.path.relpath(p, ROOT))
            for line in str(e).split("\n")[1:]:
                fld = line.strip().split(":")[0].split(".")[-1]
                if fld:
                    unmapped[fld] = unmapped.get(fld, 0) + 1
    print(f"set library: {len(sets)} sets | bridged OK={ok} | "
          f"INCOMPLETE={incomplete} | convert-err(skip)={conv_err}\n")
    if unmapped:
        print("fields the bridge does not yet carry (set count):")
        for fld, n in sorted(unmapped.items(), key=lambda kv: -kv[1]):
            print(f"  {fld:34s} {n}")
        print("\nincomplete sets:")
        for s in incomplete_sets:
            print(f"  {s}")
    else:
        print("full coverage - every convertible set bridges cleanly.")


if __name__ == "__main__":
    main()
