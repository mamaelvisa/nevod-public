# -*- coding: utf-8 -*-
"""Seismo-score table over a RunCatalog: for every test_run entry, read
metrics["seismo"] if the worker already wrote it (runs after 2026-07-09),
otherwise recompute from the entry's cycles + hourly_curves (older runs
lack hourly_curves - their hang components are then 0 and only the
tempo/concentration parts are meaningful, flagged with '~' in the table).

Usage: python scripts/seismo_report.py <catalog_root> [--top N]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.seismo import seismo_components  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog_root")
    ap.add_argument("--top", type=int, default=40, help="rows to print (most dangerous first)")
    ap.add_argument("--deposit", type=float, default=10000.0,
                    help="reference deposit for recomputed (old) entries")
    args = ap.parse_args()

    catalog = RunCatalog(args.catalog_root)
    rows = []
    for run_id in catalog.all_runs()["run_id"]:
        doc = catalog.get_document(run_id)
        for tr in doc.get("test_runs", []):
            s = tr.get("seismo")
            approx = ""
            if s is None:
                cycles = tr.get("cycles") or []
                if not cycles:
                    continue
                s = seismo_components(tr.get("hourly_curves") or {}, cycles, args.deposit)
                approx = "" if tr.get("hourly_curves") else "~"
            rows.append((
                s.get("seismo_score", 0.0), approx, run_id[:8], tr.get("engine", "?"),
                (tr.get("period") or ["?", "?"])[0],
                s.get("hang_depth_max"), s.get("masked_hang_frac"),
                s.get("max_month_share"), s.get("top3_cycle_share"),
                tr.get("net_profit_liquidation", tr.get("net_profit")),
            ))

    rows.sort(key=lambda r: r[0], reverse=True)
    hdr = f"{'score':>6} {'run_id':<9} {'eng':<6} {'from':<11} {'hangD':>6} {'mask%':>6} {'moShr':>6} {'top3':>6} {'profit':>10}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows[: args.top]:
        def _f(v, fmt="{:.2f}"):
            return "-" if v is None else fmt.format(v)
        print(f"{r[0]:>5.1f}{r[1]:<1} {r[2]:<9} {r[3]:<6} {r[4]:<11} {_f(r[5]):>6} {_f(r[6]):>6} "
              f"{_f(r[7]):>6} {_f(r[8]):>6} {_f(r[9], '{:.2f}'):>10}")
    print(f"\n{len(rows)} test_runs scanned; '~' = old entry without hourly_curves (hang components unavailable)")
    catalog.close()


if __name__ == "__main__":
    main()
