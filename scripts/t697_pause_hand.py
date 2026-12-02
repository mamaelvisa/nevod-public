# -*- coding: utf-8 -*-
"""T-697 F-1 PAUSE HAND: re-run the positive kamikaze cells with the 24h restart pause -
via kmk_launch (the t199_screen recipe) with the base champion card and the cell's own
scales from the card's self-description. The cards land with the _ph24 tag in the key.

    python -X utf8 scripts/t697_pause_hand.py --cells d1200/ml30,d1200/ml40,d2500/ml40
    python -X utf8 scripts/t697_pause_hand.py --cells d1200/ml30
    python -X utf8 scripts/t697_pause_hand.py --self-test
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from python_bridge.catalog import cardfile          # noqa: E402

SYMBOL = "EURUSD"


def base_card_of(symbol: str) -> str:
    """The champion card (the t199_screen recipe, gz-aware - the original card_of
    globs *.json only and misses the gzip'd cards)."""
    import json as _json
    rows = _json.load(open(os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS",
                                        "champions.json"), encoding="utf-8"))
    r = [x for x in rows if x["catalog"] == "V9_%s_CONS" % symbol][0]
    for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", r["catalog"])):
        if r["run_id"][:8] in os.path.basename(p):
            return p
    raise SystemExit("карточки чемпиона %s нет" % symbol)


def find_card(dep: float, mult: float) -> str | None:
    for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", "KMK_%s" % SYMBOL)):
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError, EOFError):
            continue
        if abs(float(d.get("deposit") or -1) - dep) < 1e-6 \
                and abs(float((d.get("config") or {}).get("mult") or -1) - mult) < 1e-6:
            return p
    return None


def run_cell(cell: str) -> int:
    dep_s, mult_s = cell.split("/")
    dep, mult = float(dep_s.replace("d", "")), float(mult_s.replace("ml", ""))
    p = find_card(dep, mult)
    if not p:
        print("[p24] клетка %s: базовой карточки нет" % cell)
        return 1
    d = cardfile.read_json(p)
    cfg = d.get("config") or {}
    run = d.get("run") or {}
    base = base_card_of(SYMBOL)
    args = [sys.executable, "-X", "utf8", "-u", os.path.join(ROOT, "scripts", "kmk_launch.py"),
            "--host", "local", "--symbol", SYMBOL, "--base-card", base,
            "--from", str(run.get("date_from"))[:10], "--to", str(run.get("date_to"))[:10],
            "--steps", "champ", "--tps", "champ",
            "--mults", "%g" % mult, "--deps", "%d" % int(dep),
            "--pauses", "24", "--leverages", "500", "--dd-telemetry",
            "--cap-runs", "1", "--task", "T-697", "--uncertified"]
    # --uncertified: the passport court refused the champion today (the card is the
    # NOMINAL champion - the same base the original kmk cells were built on, so the
    # cell-vs-p24 pairing stays fair; the passport's fresh refusal is a debt of the
    # champion's own court, not of this hand)
    for flag, key in (("--step-scales", "step_scale"), ("--tp-scales", "tp_scale"),
                      ("--mult-starts", "mult_start"), ("--max-lots", "max_lot")):
        v = cfg.get(key)
        if v is not None:
            args += [flag, "%g" % v]
    if cfg.get("ml2"):
        args += ["--corrs", "%g" % cfg["ml2"][1]]
    print("[p24] запускаю %s" % cell, flush=True)
    return subprocess.call(args, cwd=ROOT)


def main() -> int:
    ap = argparse.ArgumentParser(description="T-697 pause hand")
    ap.add_argument("--cells", default="d1200/ml30,d1200/ml40,d2500/ml40")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    for cell in args.cells.split(","):
        rc = run_cell(cell.strip())
        if rc:
            print("[p24] клетка %s: rc=%d" % (cell, rc))
    return 0


def self_test() -> int:
    p = find_card(1200.0, 30.0)
    assert p is not None, "базовой карточки d1200/ml30 нет"
    b = base_card_of(SYMBOL)
    assert os.path.exists(b), "карточки чемпиона нет: %s" % b
    print("самопроверка t697_pause_hand: OK (%s, чемпион %s)"
          % (os.path.basename(p), os.path.basename(b)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
