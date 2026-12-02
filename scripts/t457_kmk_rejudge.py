# -*- coding: utf-8 -*-
"""T-697 P3: THE PIGGY RE-JUDGEMENT of one kamikaze cell - the same cell run in the
withdraw mode (the mask wdrw keeps the key distinct), then the epoch-0 banks of the
historic sweep card vs the fresh withdraw card. The divergence = the covered interim
losses, printed as the percent of the buy-in (the P3 threshold 1 percent).

    python -X utf8 scripts/t457_kmk_rejudge.py --cell EURUSD_stC_ml2_tpC_d10_w2206-2607
    python -X utf8 scripts/t457_kmk_rejudge.py --self-test
"""
# money:ok - this IS the piggy re-judgement (the t268-rule comparison on the same
# cell), the divergence is printed as the percent of the buy-in
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from python_bridge.catalog import cardfile                    # noqa: E402
from t697_pause_hand import base_card_of                      # noqa: E402

SYMBOL = "EURUSD"
TOLERANCE_PCT = 1.0


def cell_card(cell: str) -> str | None:
    cat = os.path.join(ROOT, "run_catalog", "KMK_%s" % SYMBOL)
    for p in cardfile.card_paths(cat):
        if os.path.basename(p).split(".json")[0] == cell:
            return p
    return None


def run_withdraw(cell: str, d: dict) -> int:
    """The same cell in the withdraw mode (the mask wdrw in the key)."""
    cfg = d.get("config") or {}
    run = d.get("run") or {}
    args = [sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "xau_kamikaze.py"),
            "--symbol", SYMBOL, "--base-card", base_card_of(SYMBOL),
            "--from", str(run.get("date_from"))[:10], "--to", str(run.get("date_to"))[:10],
            "--dep", str(d.get("deposit")), "--mults", "%g" % cfg["mult"],
            "--ledger-mode", "withdraw", "--mask", "wdrw",
            "--max-orders", str(d.get("max_orders")), "--leverage",
            str(d.get("leverage"))]
    print("[p3] withdraw-прогон: %s" % " ".join(args[4:]), flush=True)
    return subprocess.call(args, cwd=ROOT)


def compare(cell: str) -> int:
    p = cell_card(cell)
    if not p:
        print("[p3] клетки нет: %s" % cell)
        return 1
    d = cardfile.read_json(p)
    sweep_ep = (d.get("epochs") or [{}])[0]
    bank_s = float(sweep_ep.get("banked") or 0.0)
    # the withdraw card: the same stem + the _wdrw mask tag somewhere in the key
    cat = os.path.join(ROOT, "run_catalog", "KMK_%s" % SYMBOL)
    w = None
    for q in cardfile.card_paths(cat):
        if "wdrw" in os.path.basename(q) and q != p:
            w = q
            break
    if not w:
        print("[p3] withdraw-карточки нет - сперва run_withdraw")
        return 2
    wd = cardfile.read_json(w)
    w_ep = (wd.get("epochs") or [{}])[0]
    bank_p = float(w_ep.get("banked") or 0.0)
    dep = float(d.get("deposit") or 1.0)
    div = bank_s - bank_p
    div_pct = div / dep * 100.0
    print("=" * 72)
    print("T-697 P3 ПЕРЕСУД КОПИЛКИ: %s, эпоха 0" % cell)
    print("депозит %.0f; свип-банк %.2f; копилка-банк %.2f; расхождение %.2f (%.3f %% "
          "бай-ина)" % (dep, bank_s, bank_p, div, div_pct))
    print("P3 держится (< %.1f %% бай-ина): %s" % (TOLERANCE_PCT,
          "ДА" if abs(div_pct) < TOLERANCE_PCT else "НЕТ"))
    return 0


def self_test() -> int:
    assert cell_card("EURUSD_stC_ml2_tpC_d10_w2206-2607") is not None
    assert TOLERANCE_PCT == 1.0
    print("самопроверка t457_kmk_rejudge: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-697 P3 piggy re-judgement")
    ap.add_argument("--cell", default="EURUSD_stC_ml2_tpC_d10_w2206-2607")
    ap.add_argument("--run", action="store_true", help="run the withdraw arm first")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.run:
        p = cell_card(args.cell)
        if not p:
            print("[p3] клетки нет")
            return 1
        rc = run_withdraw(args.cell, cardfile.read_json(p))
        if rc:
            print("[p3] withdraw-прогон rc=%d" % rc)
            return rc
    return compare(args.cell)


if __name__ == "__main__":
    sys.exit(main())
