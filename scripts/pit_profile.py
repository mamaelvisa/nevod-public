# -*- coding: utf-8 -*-
"""Thin CLI over python_bridge.pit_profile (library-first per the GUI-era
rule): pit profile of every completed card in a catalog, worst first.

    python -X utf8 scripts/pit_profile.py run_catalog/<NAME> [--top 25]
        [--min-depth-pct 1.0] [--json out.json]

Columns: pit_score (0-100, higher = worse staircase damage), pit_count,
worst pit ($ / % of deposit), pit_cost_ratio (share of gross climbing eaten
by pits), max recovery days, unrecovered tail. Use next to seismo: seismo
green + high pit_score = the account guard is converting shaking into
realized dents (the 2026-07-27 user insight this tool exists for)."""
import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.pit_profile import profile_card  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--min-depth-pct", type=float, default=1.0)
    ap.add_argument("--json", help="also dump full profiles (with per-pit lists) to this file")
    args = ap.parse_args()

    profiles = []
    for path in glob.glob(os.path.join(args.catalog, "*.json")):
        base = os.path.basename(path)
        if base.startswith("_") or base.endswith(".quality.json"):
            continue
        try:
            p = profile_card(path, min_depth_pct=args.min_depth_pct)
        except Exception as e:  # noqa: BLE001 - one bad card must not kill the sweep
            print(f"[pit] {base}: unreadable ({type(e).__name__}: {e})", file=sys.stderr)
            continue
        if p is not None:
            profiles.append(p)

    profiles.sort(key=lambda p: p.pit_score, reverse=True)
    print(f"{'run_id':10} {'score':>6} {'pits':>5} {'worst$':>9} {'worst%':>7} "
          f"{'cost_ratio':>10} {'rec_days':>8} {'unrec$':>9}")
    for p in profiles[:args.top]:
        print(f"{(p.run_id or '?')[:10]:10} {p.pit_score:6.1f} {p.pit_count:5d} "
              f"{p.worst_pit:9.2f} {p.worst_pit_pct:7.2f} {p.pit_cost_ratio:10.3f} "
              f"{(p.max_recovery_days if p.max_recovery_days is not None else -1):8.1f} "
              f"{p.unrecovered:9.2f}")
    print(f"... всего профилей: {len(profiles)}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump([p.as_dict() for p in profiles], f, ensure_ascii=False, indent=1)
        print(f"полные профили: {args.json}")


if __name__ == "__main__":
    main()
