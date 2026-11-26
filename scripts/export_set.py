# -*- coding: utf-8 -*-
"""P3 (ROADMAP.md's P section) - thin CLI over set_converter.export_to_set().
Loads a catalog card's config and writes the native Setka .set file text a
real MT5 terminal can load into the Tester's "Load" dialog directly - the
CLI/CP entry point for the "export to a native .set file" per-card action
(G1 parity: a GUI row-action button, once the O-series browser exists,
would call the exact same export_to_set(), not a second implementation).

Usage:
    python scripts/export_set.py <run_id> [--catalog run_catalog/EURUSD_v5_fullcosts]
                                           [--symbol EURUSD] [--out path.set]

--symbol is only needed to construct the SupervisorConfig object
export_to_set() consumes (SupervisorConfig.symbol is a required field, but
it never reaches the .set text itself - a .set has no symbol field, the
Tester's [Tester] Symbol= line is a separate concern from TesterInputs);
defaults to the card's own doc["symbol"].
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import TUNABLE_FIELDS, SupervisorConfig  # noqa: E402
from python_bridge.set_converter import export_to_set  # noqa: E402


def _cfg_from_catalog_config(config: dict, symbol: str) -> SupervisorConfig:
    """Same tolerant per-field reconstruction as SupervisorConfig.load_best()
    (config.py) - a catalog card's stored config dict is TUNABLE_FIELDS (plus
    use_probe), not necessarily every field this schema version knows about
    (an older card predates a later TUNABLE_FIELDS expansion, or a caller
    passed a partial dict - store.py's create_run() docstring: "extra keys
    ignored... but stored verbatim", it does not promise completeness
    either). Fields absent from the saved dict simply keep SupervisorConfig's
    own EA-matching default rather than raising - the same tolerance
    load_best() already established for this exact situation."""
    cfg = SupervisorConfig(symbol=symbol)
    for field in TUNABLE_FIELDS:
        if field in config:
            setattr(cfg, field, config[field])
    cfg.use_probe = config.get("use_probe", False)
    return cfg


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_id")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog", "EURUSD_v5_fullcosts"))
    ap.add_argument("--symbol", help="defaults to the card's own doc['symbol']")
    ap.add_argument("--out", help="output .set path (default: <run_id>.set in the current directory)")
    args = ap.parse_args()

    # local import (RunCatalog opens a sqlite connection at construction -
    # avoid paying for it if argparse itself fails first)
    from python_bridge.catalog.store import RunCatalog

    catalog = RunCatalog(args.catalog)
    try:
        doc = catalog.get_document(args.run_id)
    except (KeyError, FileNotFoundError) as e:
        raise SystemExit(f"run_id {args.run_id!r} not found in {args.catalog!r}: {e}")
    finally:
        catalog.close()

    symbol = args.symbol or doc.get("symbol")
    if not symbol:
        raise SystemExit("card has no symbol and --symbol wasn't given")

    cfg = _cfg_from_catalog_config(doc.get("config", {}), symbol)
    problems = cfg.validate()
    if problems:
        print("WARNING: reconstructed config fails validate() - exporting anyway "
              "(the .set is a faithful dump of whatever the card stored, not a "
              "second opinion on whether it's a sane config):", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)

    text = export_to_set(cfg)

    out_path = args.out or f"{args.run_id}.set"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)

    print(f"wrote {out_path} ({len(text.splitlines())} inputs, symbol={symbol})")
    print("NOTE (P3 scope): this is the CALM-MARKET baseline snapshot only - "
          "this clone's ADX/vol_ratio regime-adaptive scaling has no native .set "
          "representation (see set_converter.export_to_set's own docstring).")


if __name__ == "__main__":
    main()
