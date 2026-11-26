"""Merge YEAR_VERIFY re-run results into the authoritative flagged map.

Takes a base merged map (rows: [key, mt5, py, gap_pct, dollar_per_trade, tag])
and overlays one or more _results.<tag>.json files produced by
rerun_after_108.py / year_verify_campaign verdict runs (rows:
[key, symbol, py, mt5, trades, gap_pct, dollar_per_trade, ghost, verdict]).
Later overlays win. Writes a new merged json + rewrites _FLAGGED_MAP.txt.

Usage:
  python scripts/merge_flagged_map.py --base _merged_final_night2.json \
      --overlay night4b ab_toucheps --out _merged_final_night4.json \
      --title "night 4: U39..U42 (epsilon-touch ON, session windows)"
"""
import argparse
import json
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
CLEAN_THRESHOLD = 1.5  # |gap %| at or under this is clean


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True,
                    help="merged map json in run_catalog/YEAR_VERIFY")
    ap.add_argument("--overlay", nargs="+", required=True,
                    help="tags: _results.<tag>.json files, later tags win")
    ap.add_argument("--out", required=True, help="output merged json name")
    ap.add_argument("--title", required=True, help="one-line map header")
    ap.add_argument("--note", default="", help="optional extra header line")
    args = ap.parse_args()

    with open(os.path.join(OUT_DIR, args.base), encoding="utf-8") as fh:
        base = json.load(fh)
    rows = {r[0]: list(r) for r in base["rows"]}

    for tag in args.overlay:
        path = os.path.join(OUT_DIR, f"_results.{tag}.json")
        with open(path, encoding="utf-8") as fh:
            res = json.load(fh)
        for key, _symbol, py, mt5, _trades, gap, dpt, *_rest in res["rows"]:
            rows[key] = [key, mt5, py, gap, dpt, tag]
        if res.get("errors"):
            print(f"WARNING: _results.{tag}.json carries errors: "
                  f"{sorted(res['errors'])}")

    merged = sorted(rows.values(), key=lambda r: -abs(r[3]))
    flagged = [r for r in merged if abs(r[3]) > CLEAN_THRESHOLD]
    median = statistics.median(abs(r[3]) for r in merged)

    out_path = os.path.join(OUT_DIR, args.out)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"rows": merged, "flagged": [r[0] for r in flagged],
                   "median": median}, fh, indent=1, ensure_ascii=False)

    map_path = os.path.join(OUT_DIR, "_FLAGGED_MAP.txt")
    lines = [
        f"YEAR_VERIFY flagged map ({args.title})",
        f"comparable: {len(merged)}   clean<={CLEAN_THRESHOLD}%: "
        f"{len(merged) - len(flagged)}   flagged: {len(flagged)}   "
        f"median |gap| {median:.2f}%",
    ]
    if args.note:
        lines.append(f"NOTE: {args.note}")
    lines.append("")
    for key, mt5, py, gap, dpt, tag in flagged:
        lines.append(f"  {key:<12}  MT5={mt5:>10.2f} py={py:>10.2f} "
                     f"gap={gap:>7.1f}% $/tr={dpt:>6.2f}  [{tag}]")
    with open(map_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"merged {len(merged)} rows -> {out_path}")
    print(f"flagged {len(flagged)}, clean {len(merged) - len(flagged)}, "
          f"median |gap| {median:.2f}%")
    print(f"map -> {map_path}")


if __name__ == "__main__":
    main()
