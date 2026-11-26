# -*- coding: utf-8 -*-
"""XAU capital-floor study, dispatched (the hands-off replacement for the ad-hoc
scripts/xau_phase0.py pool). Each hand-set is bridged to a SupervisorConfig
(set_bridge) and every (set, deposit) combo runs through python_bridge/study.py
-> dispatch.run_jobs, so local + FARMNODE pull the work and self-size to free RAM.
No manual placement, no manual pool-sizing, no kill-and-move. Resumable cards.

  python -X utf8 scripts/xau_study.py                 # run the full matrix (dispatched)
  python -X utf8 scripts/xau_study.py --report        # matrix + capital floor
  python -X utf8 scripts/xau_study.py --validate       # fast EURUSD plumbing check
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.set_bridge import config_dict_from_set
from python_bridge.study import dispatch_configs

SYMBOL = "XAUUSD"
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
MONTHS = 50.0
SET_DIR = os.path.join(ROOT, "sets", "xau_study")
SETS = ["xau2", "xau3", "xau4", "xau5", "xau6", "xau7_40000", "xau8_45000", "xau8_50000"]
DEPOSITS = [10_000, 25_000, 50_000, 100_000, 250_000, 1_000_000]
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_STUDY")


def _flags(deposit: int) -> list:
    # static-mode + KOPILKA recipe (parity-verified equal to the raw .set run);
    # truncate-at-stop-out makes dead combos finish fast (unlike run_interleaved_fast)
    return ["--static-mode", "--conversion-mode", "static", "--interleaved",
            "--use-ledger-sweep", "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(deposit), "--grace-period-days", "21"]


def _bridge_set(name: str) -> dict:
    cfg = config_dict_from_set(os.path.join(SET_DIR, name + ".set"), SYMBOL)
    cfg["candles_for_open_first_order"] = 0   # Phase 0 recipe (see xau_phase0 docstring)
    return cfg


def run() -> None:
    cfgs = {s: _bridge_set(s) for s in SETS}
    for dep in DEPOSITS:
        jobs = {f"{s}_{dep}": cfgs[s] for s in SETS}
        # gold vectorized worker holds ~8G PRIVATE (full-window arrays per worker;
        # the ~7G mmap sidecar is shared). Measured on FARMNODE 2026-08-01: 3 workers
        # ~15-17G RSS each -> ~8G private. remote self-admits ~5 workers on a 48G
        # box; mem_per_worker_mb=3000 would over-admit -> OOM (STATE 29.07 note).
        dispatch_configs("xau_study", jobs, SYMBOL, DATE_FROM, DATE_TO, _flags(dep),
                         CATALOG, mem_per_worker_mb=8000.0, local_per_worker_gb=8.5,
                         remote_max_workers=16)
    print("[xau_study] all deposits dispatched")


def validate() -> None:
    """Fast EURUSD plumbing check: proves preflight-resync (ships --static-mode),
    run_jobs local+remote dispatch, and card writing - without a heavy gold run."""
    setp = os.path.join("sets", "Сеты с рабочего стола", "eurusd_test.set")
    cfg = config_dict_from_set(setp, "EURUSD")
    cfg["candles_for_open_first_order"] = 0
    cat = os.path.join(ROOT, "run_catalog", "_study_validate")
    for dep in (10_000, 50_000):
        dispatch_configs("validate", {f"eurusd_{dep}": cfg}, "EURUSD",
                         "2025-01-01", "2025-03-01", _flags(dep), cat,
                         mem_per_worker_mb=900.0, remote_max_workers=4, job_timeout=1800)
    print("[validate] done -> run_catalog/_study_validate/")


def report() -> None:
    cards = {}
    for s in SETS:
        for d in DEPOSITS:
            p = os.path.join(CATALOG, f"{s}_{d}.json")
            if os.path.exists(p):
                cards[(s, d)] = json.load(open(p, encoding="utf-8"))
    print(f"XAU STUDY - {len(cards)}/{len(SETS)*len(DEPOSITS)} cards (dispatched, KOPILKA)\n")
    hdr = "set".ljust(14) + "".join(f"{d//1000:>7}k" for d in DEPOSITS)

    def metric(c, key):
        m = c["payload"].get("metrics", c["payload"]) if c else {}
        return m.get(key)

    print("=== SURVIVAL (net_liq $; * survived, x stop-out) ===")
    print(hdr)
    for s in SETS:
        row = s.ljust(14)
        for d in DEPOSITS:
            c = cards.get((s, d))
            if not c:
                row += f"{'-':>8}"
                continue
            nl = metric(c, "net_profit_liquidation") or 0
            so = metric(c, "stop_out")
            row += f"{nl/1000:>7.0f}{'x' if so else '*'}"
        print(row)
    print("\n=== YIELD (withdrawn %/mo of deposit) ===")
    print(hdr)
    for s in SETS:
        row = s.ljust(14)
        for d in DEPOSITS:
            c = cards.get((s, d))
            w = metric(c, "withdrawn_profit") if c else None
            row += (f"{w/MONTHS/d*100:>8.2f}" if w is not None else f"{'-':>8}")
        print(row)
    print("\n=== CAPITAL FLOOR (smallest surviving deposit) ===")
    for s in SETS:
        floor = next((d for d in DEPOSITS if cards.get((s, d))
                      and not metric(cards[(s, d)], "stop_out")), None)
        if floor is None:
            print(f"  {s:14s}: none survived at tested deposits")
        else:
            w = metric(cards[(s, floor)], "withdrawn_profit") or 0
            print(f"  {s:14s}: floor ${floor:>9,} -> {w/MONTHS/floor*100:.2f}%/mo")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--validate", action="store_true")
    args = ap.parse_args()
    if args.report:
        report()
    elif args.validate:
        validate()
    else:
        run()


if __name__ == "__main__":
    main()
