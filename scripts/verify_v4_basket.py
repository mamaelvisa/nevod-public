# -*- coding: utf-8 -*-
"""Basket verification after the 2026-07-08 delay-model livelock fix
(commit 33f5236): the v4 catalog's python metrics were computed on buggy
code (backward fills at zero delay could inject phantom instant cycles), so
each basket config is FIRST re-run through supervisor_worker on the fixed
engine, then dispatched through the real MT5 tester, and the fresh python
metrics are compared side-by-side with MT5. Expected convergence per
ENGINE_PARITY.md's control recipe: ~1-2%.

Python re-runs go in parallel (the campaign is stopped, RAM is free); MT5
passes are inherently sequential (one Tester = one queue) and run while the
workers grind, so the wall time is max(python wave, MT5 queue) instead of
their sum."""
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import SupervisorConfig
from python_bridge.precompute_backtest_overrides import precompute, schedule_path
from python_bridge.optimize_supervisor_config import run_backtest_pass

# Diverse coverage of the 13 configs that finished before the campaign was
# stopped: the determinism-gate reference, the two biggest earners, plus
# mid-range profiles with different step/TP geometry. The TP 8-16 zone is
# deliberately absent - no pre-fix python run of it ever finished; it gets
# its own basket after recomputation (see PROGRESS.txt 2026-07-08).
BASKET = ["0ea6673f", "3c0fb03d", "df78886c", "53f43641", "dda15b8f", "68995740"]

# --reuse-mt5: skip the tester queue and reuse the results of the first full
# basket run (2026-07-08 ~12:01-12:35, terminal freshly restarted) - the MT5
# side is deterministic for a given config/period, so re-dispatching it just
# to recompute the PYTHON side (e.g. after an engine/metrics fix) wastes
# ~30 min of sequential tester time.
MT5_CACHED = {
    "0ea6673f": {"recovery_factor": 1.68893, "profit": 678.46, "equity_dd": 401.71, "trades": 362, "sharpe_ratio": 2.241},
    "3c0fb03d": {"recovery_factor": 0.99063, "profit": 5249.02, "equity_dd": 5298.67, "trades": 785, "sharpe_ratio": 1.512},
    "df78886c": {"recovery_factor": 0.526341, "profit": 3190.05, "equity_dd": 6060.8, "trades": 662, "sharpe_ratio": 0.725},
    "53f43641": {"recovery_factor": 0.840387, "profit": 1282.59, "equity_dd": 1526.19, "trades": 289, "sharpe_ratio": 0.996},
    "dda15b8f": {"recovery_factor": 0.283524, "profit": 237.59, "equity_dd": 837.99, "trades": 407, "sharpe_ratio": 0.348},
    "68995740": {"recovery_factor": 1.23753, "profit": 1139.53, "equity_dd": 920.81, "trades": 343, "sharpe_ratio": 1.886},
}
REUSE_MT5 = "--reuse-mt5" in sys.argv

CATALOG = os.path.join(ROOT, "run_catalog", "EURUSD_v4_parity_ctrl")
DATE_FROM, DATE_TO, GRACE_DAYS = datetime(2025, 1, 1), datetime(2025, 6, 1), 90

conn = sqlite3.connect(os.path.join(CATALOG, "registry.sqlite3"))
conn.row_factory = sqlite3.Row
configs = {}
for rid in BASKET:
    row = conn.execute("SELECT run_id, file_path FROM runs WHERE run_id = ?", (rid,)).fetchone()
    if row is None:
        raise SystemExit(f"{rid}: not in catalog")
    doc_path = row["file_path"]
    if not os.path.isabs(doc_path):
        doc_path = os.path.join(ROOT, doc_path)
    with open(doc_path, encoding="utf-8") as f:
        configs[rid] = json.load(f)["config"]
conn.close()

# --- 1) python re-runs on the fixed engine, all in parallel ---------------
procs = {}
for rid, c in configs.items():
    cfg_path = os.path.join(ROOT, "scripts", f"_basket_{rid}.json")
    with open(cfg_path, "w") as f:
        json.dump(c, f)
    cmd = [
        sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
        cfg_path, "EURUSD", "2025-01-01", "2025-06-01",
        "--reference-deposit", "10000", "--grace-period-days", "21",
        "--direction", "both",
        "--check-stop-out", "--account-leverage", "500",
        "--stop-out-level-percent", "50.0", "--truncate-at-stop-out",
        "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
    ]
    procs[rid] = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, cwd=ROOT)
    print(f"[python] {rid}: worker launched (pid {procs[rid].pid})", flush=True)

# --- 2) MT5 passes, sequential, while the workers grind -------------------
mt5_results = {}
tester_to = DATE_TO + timedelta(days=GRACE_DAYS)
if REUSE_MT5:
    mt5_results = {rid: MT5_CACHED[rid] for rid in BASKET}
    print("[mt5] reusing cached results from the 2026-07-08 basket run", flush=True)
for rid, c in ({} if REUSE_MT5 else configs).items():
    cfg = SupervisorConfig(
        symbol="EURUSD", timeframe="H1",
        grid_step_base_pips=c["grid_step_base_pips"],
        take_proffit_base_pips=c["take_proffit_base_pips"],
        multi_lots_factor_base=c["multi_lots_factor_base"],
        mult_stop_base=c["mult_stop_base"],
        max_lot_base=c["max_lot_base"],
        adx_trend_threshold=c["adx_trend_threshold"],
        adx_release_threshold=c["adx_release_threshold"],
        use_probe=c.get("use_probe", False),
    )
    problems = cfg.validate()
    if problems:
        raise SystemExit(f"{rid}: config invalid?! " + "; ".join(problems))
    out = schedule_path("EURUSD", file_name=f"setka_verify_basket_{rid}_EURUSD.jsonl")
    precompute(cfg, DATE_FROM, tester_to, lookback_bars=400, out_path=out)
    print(f"[mt5] {rid}: dispatching pass...", flush=True)
    mt5_results[rid] = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol="EURUSD", timeframe="H1",
        date_from=DATE_FROM, date_to=tester_to, replay_file_name=os.path.basename(out),
        deposit=10000.0, currency="USD", leverage=500, model=4, max_spread=50,
        candles_min_pips_override=0, final_grid_date=DATE_TO.strftime("%Y.%m.%d"),
        timeout_sec=900,
    )
    print(f"[mt5] {rid}: {mt5_results[rid]}", flush=True)

# --- 3) join the python workers -------------------------------------------
py_results = {}
for rid, p in procs.items():
    outs, errs = p.communicate(timeout=3600)
    if p.returncode != 0:
        print(f"[python] {rid}: WORKER FAILED rc={p.returncode}\n{errs[-2000:]}", flush=True)
        py_results[rid] = None
        continue
    payload = json.loads(outs.strip().splitlines()[-1])
    m = payload["metrics"]
    m["stopped_out"] = (payload.get("stop_out") or {}).get("outcome", {}).get("stopped_out")
    py_results[rid] = m
    print(f"[python] {rid}: net_profit={m.get('net_profit')} "
          f"liquidation={m.get('net_profit_liquidation')} "
          f"open_floating={m.get('open_cycle_floating')} "
          f"equity_dd={m.get('equity_max_drawdown')} trades={m.get('trades')} "
          f"stopped_out={m['stopped_out']}", flush=True)

# --- 4) side-by-side -------------------------------------------------------
print("\n" + "=" * 90)
print(f"{'run_id':<10}{'py liq':>12}{'mt5 profit':>12}{'gap %':>9}"
      f"{'py closed':>12}{'open flt':>10}{'py dd':>10}{'mt5 dd':>10}")
print("-" * 90)
for rid in BASKET:
    m, r = py_results.get(rid), mt5_results.get(rid)
    if not m or not r:
        print(f"{rid:<10}  -- missing a side --")
        continue
    # net_profit_liquidation is the like-for-like number: the tester
    # realizes still-open grids into its reported profit at the end of a
    # pass, net_profit alone does not (see report.compute_metrics).
    pp, mp = m.get("net_profit_liquidation"), r.get("profit")
    gap = (mp - pp) / abs(pp) * 100 if pp else float("nan")
    print(f"{rid:<10}{pp:>12.2f}{mp:>12.2f}{gap:>+9.2f}"
          f"{m.get('net_profit', float('nan')):>12.2f}"
          f"{m.get('open_cycle_floating', float('nan')):>10.2f}"
          f"{m.get('equity_max_drawdown', float('nan')):>10.2f}"
          f"{r.get('equity_dd', float('nan')):>10.2f}")
print("=" * 90)
