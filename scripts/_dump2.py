# -*- coding: utf-8 -*-
"""Decisive dda15b8f probe (task #23): rebuild the SELL engine exactly like
supervisor_worker's short side (same flags as the control recipe), but stop
the tick feed at 2025-05-12 18:00 - a few hours BEFORE the python engine
closed the April 15-level grid (21:31) and while the real pass's grid was
still holding with a static TP ~1.10692. Dumps every open order's
lvl/price/lot/time, the pendings, and the TP line with its tier inputs -
to be compared against the real fills grepped from
scripts/_diff_agentlog_dda15b8f.log."""
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np

from python_bridge import tick_cache
from python_bridge.config import SupervisorConfig
from python_bridge.engine import tiers
from python_bridge.engine.costs import SwapSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.schedule import SettingsSchedule
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.precompute_backtest_overrides import _TF_MINUTES, build_schedule_rows

DATE_FROM, DATE_TO, GRACE = datetime(2025, 1, 1), datetime(2025, 6, 1), 90
CUT = np.datetime64("2025-05-12T21:30:00")

conn = sqlite3.connect(os.path.join(ROOT, "run_catalog", "EURUSD_v4_parity_ctrl", "registry.sqlite3"))
conn.row_factory = sqlite3.Row
row = conn.execute("SELECT file_path FROM runs WHERE run_id = 'dda15b8f'").fetchone()
conn.close()
doc_path = row["file_path"]
if not os.path.isabs(doc_path):
    doc_path = os.path.join(ROOT, doc_path)
with open(doc_path, encoding="utf-8") as f:
    c = json.load(f)["config"]

import dataclasses
field_names = {f.name for f in dataclasses.fields(SupervisorConfig)}
cfg = SupervisorConfig(symbol="EURUSD", **{k: v for k, v in c.items() if k in field_names})

fetch_to = DATE_TO + timedelta(days=GRACE)
lookback_start = DATE_FROM - timedelta(minutes=_TF_MINUTES[cfg.timeframe] * 400)
pip_size = tick_cache.load_pip_size("EURUSD")
ticks = tick_cache.load_or_fetch("EURUSD", DATE_FROM, fetch_to)          # cache hit expected
bars = tick_cache.load_or_fetch_rates("EURUSD", cfg.timeframe, lookback_start, fetch_to)

rows = build_schedule_rows(cfg, bars, pip_size)
base = EngineSettings.from_supervisor_config(
    grid_step_pips=cfg.grid_step_base_pips, take_proffit_pips=cfg.take_proffit_base_pips,
    mult_stop=cfg.mult_stop_base, multi_lots_factor=cfg.multi_lots_factor_base,
    max_lot=cfg.max_lot_base, lots=0.01, max_open_orders=15,
    final_stop_trading=np.datetime64(DATE_TO.isoformat()),
)

ticks_cut = ticks[ticks["time"].values <= CUT].reset_index(drop=True)
print(f"ticks: {len(ticks_cut)} up to {ticks_cut['time'].iloc[-1]}")

engine = VectorizedTickGridEngine(
    base, pip_size=pip_size, contract_size=100_000.0, is_buy=False,
    delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    schedule=SettingsSchedule(base, rows, side="short"),
    account_leverage=500, swap_settings=SwapSettings(), commission_settings=None,
)
cycles = engine.run(ticks_cut)

last = ticks_cut.iloc[-1]
print(f"\nlast tick: bid={last['bid']} ask={last['ask']}")
print(f"cycles so far: {len([x for x in cycles if x.closed])} closed")
print(f"\nOPEN ORDERS ({len(engine.orders)}):")
for o in engine.orders:
    print(f"  lvl={o.lvl:>2} open={o.open_price:.5f} lot={o.lot:.2f} "
          f"t={str(o.open_time)[:19]} fuse_tp={o.fuse_tp}")
print(f"PENDING STOPS ({len(engine.pending_stops)}):")
for p in engine.pending_stops:
    print(f"  lvl={p.lvl:>2} price={p.price:.5f} lot={p.lot:.2f} beyond={p.beyond_tp_line}")

count = len(engine.orders) + len(engine.pending_stops)
tp_type = tiers.tp_type_for(engine.settings, count)
pips = tiers.tp_pips(engine.settings, count)
tp = engine._tp_price(last["ask"])
print(f"\nTP: {tp:.5f}  (type={tp_type} pips={pips} count={count} "
      f"ct_override={engine._ct_override_active})")
print(f"settings at cut: take_proffit={engine.settings.take_proffit} "
      f"tp_lvl1={engine.settings.take_proffit_level1}/{engine.settings.take_proffit_level1_corr} "
      f"tp_lvl2={engine.settings.take_proffit_level2}/{engine.settings.take_proffit_level2_corr} "
      f"tp_lvl3={engine.settings.take_proffit_level3} grid_step={engine.settings.grid_step}")
lots = sum(o.lot for o in engine.orders)
wavg = sum(o.open_price * o.lot for o in engine.orders) / lots if lots else 0
print(f"weighted avg (markets only): {wavg:.5f}  total lots: {lots:.2f}")

