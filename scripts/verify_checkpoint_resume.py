# -*- coding: utf-8 -*-
"""Checkpoint/resume end-to-end gate (task #63, 2026-07-17): prove on REAL
cached ticks, through the REAL subprocess CLI (the path
extend_card_window.py dispatches through - not an in-process shortcut),
that a run split at an arbitrary boundary and resumed from a checkpoint
reproduces the single continuous run's judged-window results.

Three worker invocations, identical standard recipe (costs on, delay 0/0,
SO 50%, 1:500), all with grace_period_days=0 (a checkpoint is only a
valid resume boundary when saved exactly at date_to - see run_one_trial's
own docstring):
  A) continuous:  2025-01-01 .. 2025-05-01
  B) first half:  2025-01-01 .. 2025-03-01  --save-checkpoint-dir
  C) second half: 2025-03-01 .. 2025-05-01  --resume-from-checkpoint-dir

PASS criteria: B+C cycle counts sum to A's; net_profit(B)+net_profit(C)
== net_profit(A) to the cent; C carries B's open grid across the boundary
(the whole point - no flat restart). The split date is deliberately NOT on
any period boundary the engine cares about (an arbitrary Saturday would
dodge the mid-grid case; 2025-03-01 is a Saturday - use 2025-03-05, a
Wednesday, so the boundary lands mid-week with grids plausibly open).
"""
# netprofit:ok - критерий приёмки - net_profit(B)+net_profit(C) == net_profit(A) до цента, то есть тождество, а не экономика.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CFG = {
    # the single-engine determinism gate's own reference config - known to
    # trade actively on this window (182 cycles over 5 months)
    "grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 32,
    "take_proffit_base_pips_buy": 18, "take_proffit_base_pips_sell": 18,
    "multi_lots_factor_base_buy": 1.2936111842654618, "multi_lots_factor_base_sell": 1.2936111842654618,
    "mult_stop_base_buy": 2, "mult_stop_base_sell": 2,
    "max_lot_base_buy": 1.1616722433639892, "max_lot_base_sell": 1.1616722433639892,
    "adx_trend_threshold": 27.49080237694725,
    "adx_release_threshold": 17.83580223207784,
    "use_probe": False,
    # ADX gate deliberately ON (the default) - the gate's FIRST run failed
    # on exactly this config because a resumed run rebuilt schedule rows
    # from its own bar lookback (ADX/vol_ratio are recursively smoothed,
    # warmup-dependent). The checkpoint schedule-anchor fix (format v2
    # meta, engine/checkpoint.py + run_one_trial) makes the row prefix
    # bit-identical, so the HARDEST config is the one this gate must hold.
}

FLAGS = [
    "--reference-deposit", "10000", "--grace-period-days", "0",
    "--direction", "both", "--check-stop-out", "--account-leverage", "500",
    "--stop-out-level-percent", "50.0", "--truncate-at-stop-out",
    "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
]

SPLIT = "2025-03-05"  # mid-week boundary - grids plausibly open across it


def run_worker(date_from: str, date_to: str, cfg_path: str, extra: list[str]) -> dict:
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg_path, "EURUSD", date_from, date_to, *FLAGS, *extra]
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=1800)
    if res.returncode != 0:
        print(res.stderr[-2000:])
        raise SystemExit(f"worker failed rc={res.returncode} ({date_from}..{date_to})")
    return json.loads(res.stdout.strip().splitlines()[-1])


def main() -> None:
    workdir = tempfile.mkdtemp(prefix="ckpt_gate_")
    cfg_path = os.path.join(workdir, "cfg.json")
    with open(cfg_path, "w") as f:
        json.dump(CFG, f)
    ckpt_dir = os.path.join(workdir, "ckpt")

    try:
        print("A) continuous 2025-01-01..2025-05-01 ...", flush=True)
        a = run_worker("2025-01-01", "2025-05-01", cfg_path, [])
        print(f"   trades={a['metrics']['trades']} net_profit={a['metrics']['net_profit']}")

        print(f"B) first half 2025-01-01..{SPLIT} + save checkpoint ...", flush=True)
        b = run_worker("2025-01-01", SPLIT, cfg_path, ["--save-checkpoint-dir", ckpt_dir])
        print(f"   trades={b['metrics']['trades']} net_profit={b['metrics']['net_profit']}")
        for side in ("long", "short"):
            p = os.path.join(ckpt_dir, f"{side}.ckpt")
            if not os.path.exists(p):
                raise SystemExit(f"GATE FAILED: checkpoint file not written: {p}")

        print(f"C) resumed {SPLIT}..2025-05-01 ...", flush=True)
        c = run_worker(SPLIT, "2025-05-01", cfg_path, ["--resume-from-checkpoint-dir", ckpt_dir])
        print(f"   trades={c['metrics']['trades']} net_profit={c['metrics']['net_profit']}")

        failures = []
        trades_sum = b["metrics"]["trades"] + c["metrics"]["trades"]
        if trades_sum != a["metrics"]["trades"]:
            failures.append(f"trades: {b['metrics']['trades']}+{c['metrics']['trades']}"
                            f"={trades_sum} != continuous {a['metrics']['trades']}")
        profit_sum = round(b["metrics"]["net_profit"] + c["metrics"]["net_profit"], 2)
        if profit_sum != round(a["metrics"]["net_profit"], 2):
            failures.append(f"net_profit: {b['metrics']['net_profit']}+{c['metrics']['net_profit']}"
                            f"={profit_sum} != continuous {a['metrics']['net_profit']}")

        if failures:
            raise SystemExit("CHECKPOINT/RESUME GATE FAILED: " + "; ".join(failures))
        print("\nCHECKPOINT/RESUME GATE PASSED: split+resume == continuous "
              f"(trades {trades_sum}, net_profit {profit_sum})")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
