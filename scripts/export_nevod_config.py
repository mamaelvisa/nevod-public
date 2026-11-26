# -*- coding: utf-8 -*-
"""P4 (ROADMAP.md's P section) - "export to Nevod format for the live bot".

Investigated 2026-07-12 whether this was already done: catalog/store.py's
create_run() already stores doc["config"] = {**config, "use_probe": ...},
where callers (optimize_supervisor_config_fast.py's _config_dict()) pass
{f: getattr(cfg, f) for f in TUNABLE_FIELDS} - i.e. every catalog card
already carries a JSON dict of the trading-relevant SupervisorConfig
fields. NOT a full-fidelity SupervisorConfig dump though: TUNABLE_FIELDS
(~117 fields, config.py) deliberately excludes several real dataclass
fields that have no search-space entry - symbol/timeframe/bars, adx_period/
atr_period/vol_baseline_bars/vol_ratio_min/vol_ratio_max, grid_step_min/
max_pips, multi_lots_factor_min/max, the four probe_* GEOMETRY fields
(probe_grid_step_pips/probe_take_profit_pips/probe_multi_lots_factor/
probe_base_lot - probe_level_threshold/probe_cut_multiplier ARE in
TUNABLE_FIELDS, the other four aren't), poll_interval_sec/ttl_sec/
command_file_name. A campaign almost never varies those (search_space.py
never samples them), so reconstructing SupervisorConfig(symbol=doc
["symbol"], **doc["config"]) is USUALLY faithful in practice - but it is a
default-filled reconstruction, not a guaranteed-lossless one, and nothing
in the schema enforces that a given card's process never used a
non-default value for one of them. Documented here rather than silently
assumed.

This script is the cheap, honest version of P4 given that finding: it
dumps doc["symbol"] + doc["config"] verbatim as JSON (no attempt to
reconstruct/round-trip a full SupervisorConfig object as P3's set_converter.
export_to_set() does for the .set format - the live bot itself doesn't
exist yet, per ROADMAP.md's own P4 note that scoping it further belongs in
a dedicated future conversation, not this tester roadmap). Whoever builds
the live bot's config loader decides whether this projection is sufficient
or needs the extra fields added to TUNABLE_FIELDS/doc["config"] first.

Usage:
    python scripts/export_nevod_config.py <run_id> [--catalog run_catalog/EURUSD_v5_fullcosts]
                                                    [--out path.json]
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_id")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog", "EURUSD_v5_fullcosts"))
    ap.add_argument("--out", help="output .json path (default: <run_id>_nevod.json in the current directory)")
    args = ap.parse_args()

    from python_bridge.catalog.store import RunCatalog

    catalog = RunCatalog(args.catalog)
    try:
        doc = catalog.get_document(args.run_id)
    except (KeyError, FileNotFoundError) as e:
        raise SystemExit(f"run_id {args.run_id!r} not found in {args.catalog!r}: {e}")
    finally:
        catalog.close()

    payload = {"symbol": doc.get("symbol"), **doc.get("config", {})}

    out_path = args.out or f"{args.run_id}_nevod.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    print(f"wrote {out_path} ({len(payload)} fields, symbol={payload['symbol']})")


if __name__ == "__main__":
    main()
