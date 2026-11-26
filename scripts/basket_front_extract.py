# -*- coding: utf-8 -*-
"""Extract the recF-vs-net_liq Pareto fronts from one or more PARETO* run
catalogs - the candidate pool for the multi-currency basket (project
direction 2026-07-29: "отбор сетов для мультивалютной корзины: стабильная
прибыль, минимальный риск баланса; судья - walk-forward").

Reads card JSONs DIRECTLY off disk (the file_path column of the catalog's
SQL index), NOT through RunCatalog.get_document - the per-card hmac/checksum
verify made a 5x600-card sweep take minutes; this is a read-only analysis
extraction over our own campaign output, so the seal check buys nothing
here. Completed trials only (a card with a pruned_reason / error test_run
carries no metrics); the front is the non-dominated set maximizing BOTH
equity_recovery_factor AND net_profit_liquidation, printed net_liq-first.

NOTE (perf): json.load still parses each card WHOLE, including any fat
hourly_curves/cycles arrays a non-vacuumed campaign leaves on every trial
(5-7MB/card) - a fresh un-vacuumed PARETO* catalog can take minutes for the
full sweep. Run scripts/catalog_vacuum.py on the catalog first (it strips
those arrays from non-finalists, preserving finalists) to make this instant.

    python -X utf8 scripts/basket_front_extract.py [PAIR ...] [--json OUT]
        PAIR defaults to the five clean basket pairs; each maps to
        run_catalog/PARETO3_<PAIR>.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog import RunCatalog  # noqa: E402

DEFAULT_PAIRS = ["EURUSD", "AUDUSD", "USDCAD", "EURCAD", "GBPUSD"]
# the two campaign objectives, plus the risk metrics worth showing alongside
_RECF = "equity_recovery_factor"
_NETLIQ = "net_profit_liquidation"


def _completed_rows(catalog_dir: str) -> list[dict]:
    """(recF, net_liq, config, risk metrics) for every completed trial in a
    catalog, read straight from the card files."""
    c = RunCatalog(catalog_dir)
    try:
        df = c.all_runs()
    finally:
        c.close()
    rows = []
    for _, r in df.iterrows():
        fp = r.get("file_path")
        if not fp:
            continue
        path = fp if os.path.isabs(fp) else os.path.join(ROOT, fp)
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        trs = doc.get("test_runs") or []
        if not trs:
            continue
        tr = trs[-1]
        if tr.get("pruned_reason") or tr.get("error"):
            continue
        recf, nl = tr.get(_RECF), tr.get(_NETLIQ)
        if recf is None or nl is None:
            continue
        rows.append({
            "run_id": doc.get("run_id"), "recF": float(recf), "net_liq": float(nl),
            "net_profit": tr.get("net_profit"),
            "dd_pct": tr.get("balance_max_drawdown_abs_pct"),
            "trades": tr.get("trades"), "config": doc.get("config") or {},
        })
    return rows


def pareto_front(rows: list[dict]) -> list[dict]:
    """Non-dominated set maximizing recF AND net_liq, sorted net_liq-desc."""
    front = []
    for r in rows:
        dominated = any(
            o["recF"] >= r["recF"] and o["net_liq"] >= r["net_liq"]
            and (o["recF"] > r["recF"] or o["net_liq"] > r["net_liq"])
            for o in rows)
        if not dominated:
            front.append(r)
    return sorted(front, key=lambda x: -x["net_liq"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pairs", nargs="*", default=DEFAULT_PAIRS)
    ap.add_argument("--prefix", default="PARETO3", help="catalog name prefix")
    ap.add_argument("--json", help="also dump the fronts as JSON here")
    args = ap.parse_args()

    out = {}
    for p in args.pairs:
        cat = os.path.join(ROOT, "run_catalog", f"{args.prefix}_{p}")
        if not os.path.isdir(cat):
            print(f"=== {p}: no catalog {args.prefix}_{p} ===")
            continue
        rows = _completed_rows(cat)
        front = pareto_front(rows)
        out[p] = front
        print(f"=== {p}: {len(rows)} completed, front {len(front)} ===")
        for r in front:
            print(f"  {r['run_id'][:10]} recF={r['recF']:+.3f} "
                  f"net_liq={r['net_liq']:+9.1f} net={(r['net_profit'] or 0):+9.1f} "
                  f"DD%={r['dd_pct']} trades={r['trades']}")

    if args.json:
        json.dump(out, open(args.json, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print(f"\nfronts -> {args.json}")


if __name__ == "__main__":
    main()
