# -*- coding: utf-8 -*-
"""Cycle-in-cycle decomposition for ONE v4 catalog config - the same method
that exposed the candle-filter divergence on 2026-07-07 (PROGRESS.txt), now
as a repo script instead of a throwaway scratchpad one.

Runs the real MT5 pass (isolating its cycles by snapshotting the line count
of the append-only Common\\Files\\setka_grid_stats.jsonl before/after) and a
python worker (payload["cycles"]) for the same config, matches cycles
chronologically per direction, and reports:
  - the first structural divergences (unmatched/extra cycles, level splits)
  - per-cycle profit deltas on matched pairs (a consistent python-positive
    drift on matched cycles is the TP-fill-price-overshoot signature;
    structural drift points at grid mechanics instead)

Usage: python scripts\\diff_cycles_v4.py <run_id> [--skip-mt5] [--skip-python]
(--skip-* reuse the artifacts a previous invocation left in scripts/_diff_*)
"""
# netprofit:ok - печатает net_profit ОДНОГО конфига как диагностику разложения циклов, экономического вердикта не выносит.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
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

GRID_STATS = os.path.join(os.environ["APPDATA"], "MetaQuotes", "Terminal",
                          "Common", "Files", "setka_grid_stats.jsonl")
CATALOG = os.path.join(ROOT, "run_catalog", "EURUSD_v4_parity_ctrl")
DATE_FROM, DATE_TO, GRACE_DAYS = datetime(2025, 1, 1), datetime(2025, 6, 1), 90

rid = sys.argv[1]
skip_mt5 = "--skip-mt5" in sys.argv
skip_python = "--skip-python" in sys.argv

conn = sqlite3.connect(os.path.join(CATALOG, "registry.sqlite3"))
conn.row_factory = sqlite3.Row
row = conn.execute("SELECT run_id, file_path FROM runs WHERE run_id = ?", (rid,)).fetchone()
conn.close()
if row is None:
    raise SystemExit(f"{rid}: not in catalog")
doc_path = row["file_path"]
if not os.path.isabs(doc_path):
    doc_path = os.path.join(ROOT, doc_path)
with open(doc_path, encoding="utf-8") as f:
    c = json.load(f)["config"]
print(f"config {rid}: {json.dumps(c)}", flush=True)

real_cycles_path = os.path.join(ROOT, "scripts", f"_diff_real_{rid}.json")
py_payload_path = os.path.join(ROOT, "scripts", f"_diff_py_{rid}.json")

# --- real MT5 side -----------------------------------------------------------
if not skip_mt5:
    with open(GRID_STATS, encoding="utf-8") as f:
        lines_before = sum(1 for _ in f)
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
    tester_to = DATE_TO + timedelta(days=GRACE_DAYS)
    out = schedule_path("EURUSD", file_name=f"setka_diff_{rid}_EURUSD.jsonl")
    precompute(cfg, DATE_FROM, tester_to, lookback_bars=400, out_path=out)
    print(f"[mt5] dispatching pass (grid_stats lines before: {lines_before})...", flush=True)
    result = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol="EURUSD", timeframe="H1",
        date_from=DATE_FROM, date_to=tester_to, replay_file_name=os.path.basename(out),
        deposit=10000.0, currency="USD", leverage=500, model=4, max_spread=50,
        candles_min_pips_override=0, final_grid_date=DATE_TO.strftime("%Y.%m.%d"),
        timeout_sec=900,
    )
    print(f"[mt5] {result}", flush=True)
    # the agent log holds order-level ground truth (every fill/TP with
    # prices) but retains ONLY the most recent pass - snapshot it NOW
    # (lesson of 2026-07-08: dda15b8f's order data was lost to the next pass)
    import glob as _glob
    import shutil as _shutil
    for agent_log in _glob.glob(r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"):
        _shutil.copy2(agent_log, os.path.join(ROOT, "scripts", f"_diff_agentlog_{rid}.log"))
    with open(GRID_STATS, encoding="utf-8") as f:
        all_lines = f.read().splitlines()
    real = [json.loads(ln) for ln in all_lines[lines_before:]]
    with open(real_cycles_path, "w", encoding="utf-8") as f:
        json.dump({"mt5_result": result, "cycles": real}, f)
    print(f"[mt5] captured {len(real)} cycles -> {real_cycles_path}", flush=True)
else:
    with open(real_cycles_path, encoding="utf-8") as f:
        real = json.load(f)["cycles"]
    print(f"[mt5] reusing {len(real)} cycles from {real_cycles_path}", flush=True)

# --- python side -------------------------------------------------------------
if not skip_python:
    cfg_path = os.path.join(ROOT, "scripts", f"_diff_cfg_{rid}.json")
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
    print("[python] running worker...", flush=True)
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=3600)
    if res.returncode != 0:
        print(res.stderr[-3000:])
        raise SystemExit(f"worker failed rc={res.returncode}")
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    with open(py_payload_path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    print(f"[python] net_profit={payload['metrics'].get('net_profit')} "
          f"cycles={len(payload.get('cycles', []))} -> {py_payload_path}", flush=True)
else:
    with open(py_payload_path, encoding="utf-8") as f:
        payload = json.load(f)
    print(f"[python] reusing payload ({len(payload.get('cycles', []))} cycles)", flush=True)

py = payload.get("cycles", [])

# --- match + report ----------------------------------------------------------
def _t(s):
    if s is None:
        return None
    s = s.strip()
    if len(s) > 4 and s[4] == ".":  # MT5 "2025.01.02 10:03:00"
        s = s[:10].replace(".", "-") + s[10:]
    s = s.replace("T", " ")
    s = s.split(".")[0].split("+")[0]  # drop fractional seconds / tz
    return datetime.fromisoformat(s)

for side, label in ((1, "BUY"), (-1, "SELL")):
    r_side = sorted((x for x in real if x["direction"] == side), key=lambda x: _t(x["open_time"]))
    p_side = sorted((x for x in py if x["direction"] == side), key=lambda x: _t(x["open_time"]))
    print(f"\n=== {label}: real={len(r_side)} python={len(p_side)} ===")
    i = j = 0
    matched, deltas, shown = 0, [], 0
    TOL = timedelta(minutes=5)
    while i < len(r_side) and j < len(p_side):
        rt, pt = _t(r_side[i]["open_time"]), _t(p_side[j]["open_time"])
        if abs(rt - pt) <= TOL:
            d = p_side[j]["profit"] - r_side[i]["profit"]
            deltas.append(d)
            matched += 1
            if (abs(d) > 1.0 or r_side[i]["levels"] != p_side[j]["levels"]) and shown < 12:
                print(f"  ~ open {rt} | levels r={r_side[i]['levels']} p={p_side[j]['levels']}"
                      f" | profit r={r_side[i]['profit']:.2f} p={p_side[j]['profit']:.2f} d={d:+.2f}"
                      f" | close r={_t(r_side[i]['close_time'])} p={_t(p_side[j]['close_time'])}")
                shown += 1
            i += 1
            j += 1
        elif rt < pt:
            if shown < 12:
                print(f"  R-ONLY open {rt} levels={r_side[i]['levels']} profit={r_side[i]['profit']:.2f}"
                      f" close={_t(r_side[i]['close_time'])}")
                shown += 1
            i += 1
        else:
            if shown < 12:
                print(f"  P-ONLY open {pt} levels={p_side[j]['levels']} profit={p_side[j]['profit']:.2f}"
                      f" close={_t(p_side[j]['close_time'])}")
                shown += 1
            j += 1
    if i < len(r_side):
        print(f"  ... +{len(r_side) - i} more real-only cycles")
    if j < len(p_side):
        print(f"  ... +{len(p_side) - j} more python-only cycles")
    if deltas:
        deltas.sort()
        n = len(deltas)
        print(f"  matched={matched}  profit delta (py-real): sum={sum(deltas):+.2f}"
              f"  mean={sum(deltas)/n:+.4f}  median={deltas[n//2]:+.4f}"
              f"  min={deltas[0]:+.2f}  max={deltas[-1]:+.2f}")
