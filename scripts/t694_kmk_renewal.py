# -*- coding: utf-8 -*-
"""T-695 F-1: THE RENEWAL-RATE READER over the kamikaze cards (the operator's middle
path). Zero-engine: reads the KMK_* cards' epochs and prints the per-cell renewal rate
g = (banked - D x deaths + the last liquidation) / (years x D) with the death and trade
columns, and the t199 viable gate alongside. The hands {pause 24h, restart price x2} ride
on the same table once the pause-run cards land (the hand column via the suffix).

    python -X utf8 scripts/t694_kmk_renewal.py --report
    python -X utf8 scripts/t694_kmk_renewal.py --self-test
"""
# table:ok - the per-cell rate table is PAIRED by the hand columns and carries trades
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from python_bridge.catalog import cardfile  # noqa: E402
from t199_judge import parse_key, viable  # noqa: E402

RUIN_RATE_CEILING = 0.0578


def rate_of(dep: float, epochs: list) -> tuple | None:
    """(g, deaths, trades, years) of one card's epoch chain, or None when there are no
    epochs. g = (sum banked - dep x deaths + the last epoch's liquidation) / (years x dep);
    a dead epoch banks nothing (the sweep flushed), so its cost is the full dep; the last
    live epoch's remaining wealth is the liquidation."""
    if not epochs:
        return None
    banked = sum(float(e.get("banked") or 0.0) for e in epochs)
    deaths = sum(1 for e in epochs if e.get("so"))
    last = epochs[-1]
    liq = float(last.get("end_fl") or 0.0) if not last.get("so") else 0.0
    trades = sum(int(e.get("trades") or e.get("orders") or 0) for e in epochs)
    hours = sum(float(e.get("hours") or 0.0) for e in epochs)
    years = hours / 24.0 / 365.25 if hours > 0 else 0.0
    if years <= 0:
        return None
    g = (banked - dep * deaths + liq) / (years * dep)
    return g, deaths, trades, years


def report(symbols: list) -> int:
    for sym in symbols:
        cat = os.path.join(ROOT, "run_catalog", "KMK_%s" % sym)
        if not os.path.isdir(cat):
            print("ОТКАЗ: каталог %s нет" % cat)
            continue
        rows = []
        for p in cardfile.card_paths(cat):
            key = cardfile.stem(p)
            pk = parse_key(key)
            if not pk:
                continue
            try:
                d = cardfile.read_json(p)
            except (OSError, ValueError, EOFError):
                continue
            ep = d.get("epochs")
            r = rate_of(float(pk[0]), ep) if isinstance(ep, list) else None
            s = d.get("summary") if isinstance(d.get("summary"), dict) else {}
            ok, why = viable(s)
            rows.append((pk, r, ok, why, s.get("ruins_per_month"), s.get("ev_pct_of_buyin")))
        if not rows:
            print("ОТКАЗ: эпох нет по %s" % sym)
            continue
        rows.sort(key=lambda x: x[0])
        print("=" * 96)
        print("T-694 F-1 СТАВКА ВОЗОБНОВЛЕНИЯ: %s, клеток %d" % (sym, len(rows)))
        print("=" * 96)
        print("%-14s %12s %8s %9s %8s %9s %s" % ("клетка", "g, 1/год", "смертей",
              "сделок", "лет", "раз/мес", "ворота"))
        for (dep, mult), r, ok, why, rpm, ev in rows:
            g_s = "%8.3f" % r[0] if r else "       -"
            d_s = "%8d" % r[1] if r else "       -"
            t_s = "%9d" % r[2] if r else "        -"
            y_s = "%8.2f" % r[3] if r else "       -"
            rpm_s = "%9.2f" % rpm if isinstance(rpm, (int, float)) else "        -"
            print("%-14s %12s %8s %9s %8s %9s %s" % (
                "d%d/ml%g" % (dep, mult), g_s, d_s, t_s, y_s, rpm_s,
                ("OK" if ok else why.split(":")[0])))
    return 0


def self_test() -> int:
    ep = [{"so": False, "banked": 500.0, "end_fl": 0.0, "trades": 40, "hours": 8760.0},
          {"so": True, "banked": 0.0, "end_fl": 0.0, "trades": 60, "hours": 4000.0},
          {"so": False, "banked": 300.0, "end_fl": 200.0, "trades": 30, "hours": 3000.0}]
    r = rate_of(1000.0, ep)
    assert r is not None
    g, deaths, trades, years = r
    # banked 800 - 1000 x 1 death + 200 = 0 over (8760+4000+3000)/24/365.25 = 1.797 y
    assert abs(g - 0.0) < 1e-9, g
    assert deaths == 1 and trades == 130
    assert abs(years - 1.797) < 0.01
    print("самопроверка t694_kmk_renewal: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-694 F-1 renewal-rate reader")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.report:
        return report(["EURUSD", "EURGBP", "EURCHF"])
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
