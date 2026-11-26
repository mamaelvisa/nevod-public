"""Post-campaign verification for EURUSD_v4_parity_ctrl: pick the top run by
(equity-based) recovery_factor from the catalog, dispatch the identical
config through the real MT5 tester (pipeline already sends
CandlesToOpen1Order=0; tester natively matches the control recipe: swap
always on, no commission on this demo, no execution delay), and print the
side-by-side. Expected convergence per ENGINE_PARITY.md: ~1%."""
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

from python_bridge.config import SupervisorConfig
from python_bridge.precompute_backtest_overrides import precompute, schedule_path
from python_bridge.optimize_supervisor_config import run_backtest_pass

CATALOG = os.path.join(_ROOT, "run_catalog", "EURUSD_v4_parity_ctrl")
DATE_FROM, DATE_TO, GRACE_DAYS = datetime(2025, 1, 1), datetime(2025, 6, 1), 90

conn = sqlite3.connect(os.path.join(CATALOG, "registry.sqlite3"))
conn.row_factory = sqlite3.Row
row = conn.execute("""
    SELECT r.run_id, r.file_path, t.recovery_factor, t.profit, t.equity_dd, t.trades
    FROM runs r JOIN test_runs t ON r.run_id = t.run_id
    WHERE t.recovery_factor IS NOT NULL
    ORDER BY t.recovery_factor DESC LIMIT 1
""").fetchone()
conn.close()
if row is None:
    raise SystemExit("no completed runs with a recovery_factor in the catalog yet")

doc_path = row["file_path"]
if not os.path.isabs(doc_path):
    doc_path = os.path.join(_ROOT, doc_path)
with open(doc_path, encoding="utf-8") as f:
    c = json.load(f)["config"]

print(f"TOP PICK: run_id={row['run_id']}")
print(f"  python: profit={row['profit']}, equity_dd={row['equity_dd']}, "
      f"recovery_factor={row['recovery_factor']}, cycles={row['trades']}")
print(f"  config: {json.dumps(c)}")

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
    raise SystemExit("top config invalid?! " + "; ".join(problems))

tester_to = DATE_TO + timedelta(days=GRACE_DAYS)
out = schedule_path("EURUSD", file_name=f"setka_verify_v4top_{row['run_id']}_EURUSD.jsonl")
print(f"precomputing schedule -> {out}")
precompute(cfg, DATE_FROM, tester_to, lookback_bars=400, out_path=out)

print("dispatching MT5 pass (Model=4, leverage=500, deposit=10000)...")
result = run_backtest_pass(
    seq=int(time.time() * 1000), ea_name="release5", symbol="EURUSD", timeframe="H1",
    date_from=DATE_FROM, date_to=tester_to, replay_file_name=os.path.basename(out),
    deposit=10000.0, currency="USD", leverage=500, model=4, max_spread=50,
    candles_min_pips_override=0, final_grid_date=DATE_TO.strftime("%Y.%m.%d"),
    timeout_sec=900,
)

print()
print(f"REAL MT5 : {result}")
print(f"PYTHON   : profit={row['profit']}, equity_dd={row['equity_dd']}, recovery_factor={row['recovery_factor']}")
gap = (result["profit"] - row["profit"]) / abs(row["profit"]) * 100 if row["profit"] else float("nan")
print(f"profit gap: {gap:+.2f}%")
