# -*- coding: utf-8 -*-
"""Determinism A/B gate for the 2026-07-07 memory optimization (CurveBuffer
+ precomputed-candidate rescan in tick_core_fast.py): re-run the v4
campaign's reference config 0ea6673f through supervisor_worker with the
EXACT campaign flags and require the catalog-recorded metrics to reproduce
EXACTLY. Must pass before the v4 campaign is relaunched on optimized code.

Reference (catalog run_catalog/EURUSD_v4_parity_ctrl, run 0ea6673f, also
reproduced by 14caaf17 pre-optimization):
  profit=670.30  equity_max_drawdown=518.44  equity_recovery_factor=1.2929
  equity_ulcer_index=1.0545  equity_martin_ratio=635.6718
  expected_payoff=3.4026  trades(cycles)=197  stopped_out=False
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 2026-07-11: SupervisorConfig's tiered base fields became buy/sell pairs
# (the search-space expansion) - the SAME values on both sides here
# reproduces the exact pre-expansion symmetric config bit-for-bit (this is
# what the EXPECTED numbers below were anchored against).
CFG = {
    "grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 32,
    "take_proffit_base_pips_buy": 18, "take_proffit_base_pips_sell": 18,
    "multi_lots_factor_base_buy": 1.2936111842654618, "multi_lots_factor_base_sell": 1.2936111842654618,
    "mult_stop_base_buy": 2, "mult_stop_base_sell": 2,
    "max_lot_base_buy": 1.1616722433639892, "max_lot_base_sell": 1.1616722433639892,
    "adx_trend_threshold": 27.49080237694725,
    "adx_release_threshold": 17.83580223207784,
    "use_probe": False,
}
EXPECTED = {
    # NB: the worker payload calls it net_profit; the catalog's SQL column
    # "profit" is mapped from it by store._sql_summary_fields.
    # Baseline history (all 2026-07-08): pre-livelock-fix 670.30/.../197
    # carried 3 phantom cycles; post-fix 700.56/.../194; re-anchored again
    # after op_stop pendings + market-price fills + TP digit rounding
    # (dce5e0a/95e7721/7dbdcf7) 672.48/.../190 - MT5 basket agreement +0.89%
    # on this config; re-anchored after the schedule apply-timing fix (rows
    # trade one tick late, post_tick_handler semantics - the fix that made
    # dda15b8f's stuck-cycle fills match the real pass to the second)
    # 669.07/.../189; re-anchored after the ulp-exactness pass (pip->price
    # via int points * Point like the EA, add-trigger compares distance >=
    # step instead of an anchor+step threshold, integer spread points).
    # Reproducibility cross-checked: gate run == basket worker run.
    # ...re-anchored once more after the ScheduleCursor fix (bridge_replay
    # applies ONLY landed rows - pre-pass rows are jumped over) + native
    # .set input defaults as the schedule base (3c0fb03d first cycle)
    # 670.52/.../183; re-anchored after COMMISSION was proven charged by
    # the demo tester (0.001%/deal - solved from three real no-loss TP
    # values) and enabled in the recipe (both legs realized + entry leg in
    # the no-loss TP line) 660.81/508.91/181; re-anchored 2026-07-09 after
    # the MaxSpread units fix (defines.mqh:844 pre-multiplies MaxSpread by
    # bit_multiplier - the spread gate was 10x stricter than the EA's and
    # the op_stop gap anchor sat 45 pips too close to the market; found
    # via the a49bc09e knee-7 tariff-night divergence, real fill matched
    # after fix at the event itself) 661.16/504.87/179; re-anchored again
    # 2026-07-09 after the SAME-TICK REOPEN fix (the tester's server
    # executes a basket TP before the EA's OnTick, so the next cycle's
    # knee 1 opens on the very close tick - the port used to skip it and
    # reopen a tick later; with it a49bc09e matches the real pass 90/90
    # cycles to the second, liquidation -264.95 vs real -239.19).
    # ...and re-anchored 2026-07-09 (third time today) after the SWAP
    # NIGHT-CALENDAR fix (trading midnights only - no Sat/Sun rollovers,
    # triple on Thursday 00:00 = Wednesday night) + the short rate solved
    # to +2.85 from three real cycles (spec says 2.5, tester charges 2.85;
    # a49bc09e per-cycle drift collapsed: all 70 BUY cycles within 0.5$).
    # equity_ulcer_index/equity_martin_ratio re-anchored 2026-07-15: these
    # two are curve-integral metrics over the FULL simulated range
    # (judged window + grace tail), unlike net_profit/max_drawdown/trades
    # which stay judged-window-only - a prior uncommitted edit changed
    # --grace-period-days from 90 to 21 (matching LAB_MANUAL's standard
    # "full recipe") without refreshing these two derived numbers, so the
    # gate spuriously failed even though nothing about the engine had
    # changed (net_profit/drawdown/recovery_factor/trades all still
    # matched exactly at the old values).
    # Re-anchored 2026-07-19 (task #107): the TRADE-SESSION [Market closed]
    # model landed (TickGridEngine.trade_closed_windows - the tester
    # rejects order sends inside the symbol's daily trade break, FX
    # [00:00, 00:05), evidenced by `failed ... [Market closed]` lines in
    # EVERY saved real EURUSD agent log). A/B on this exact config located
    # the change precisely: the old engine opened a BUY cycle at
    # 2025-03-11T00:00:00 - INSIDE the break, an open the real tester
    # structurally rejects - the new one opens it at 00:05:00; paths
    # re-sync to within seconds by 08:32 the same day, net +3.47/+1 cycle.
    # The old values encoded that phantom midnight open (182 trades);
    # these encode the session-faithful run.
    #
    # RE-BASELINE 2026-07-27 (ms tick re-download, task #40): the anchor
    # EURUSD window was re-downloaded at TRUE ms resolution (time_msc) -
    # same 14,984,349 ticks, so net_profit/trades/expected_payoff survived
    # BYTE-IDENTICAL (677.23/183/3.7007); only the equity-CURVE shape
    # metrics moved a hair (sub-second timestamps shift equity marks across
    # hour keys: max_dd 504.61 -> 505.31 etc.). Two consecutive runs on the
    # ms data agree bit-for-bit; values below are that new anchor.
    #
    # RE-BASELINE 2026-08-18 (T-091, OPERATOR DECISION): the two rounding
    # flags - round_costs_to_cents and mt5_price_rounding - became DEFAULT ON.
    # They are a fix, not an option: the tester books each deal's commission
    # in whole cents (0.0873 -> 0.09), which drops the no-loss level by
    # exactly half a point, and NormalizeDouble rounds the DECIMAL
    # representation at 15 significant digits half-away-from-zero while
    # python's round() rounds the BINARY number half-to-even. Measured at the
    # terminal itself with tools/tp_probe/tp_probe.mq5. On gold the pair took
    # exact entry-price agreement 89.8% -> 97.7% and p95 deviation 9 points
    # -> 0. The anchor was RE-TAKEN rather than protected: keeping it meant
    # shipping the engine with the known-wrong rounding as its default.
    #
    # WHAT THE FLAGS COST THIS ANCHOR, measured by running this very gate
    # both ways on the same code (flags injected through CFG, defaults
    # untouched) before the defaults were flipped:
    #     net_profit             677.23   -> 677.83   (+0.60, +0.09%)
    #     equity_recovery_factor 1.3402   -> 1.3414   (+0.09%)
    #     equity_martin_ratio    600.3335 -> 600.8892 (+0.09%)
    #     expected_payoff        3.7007   -> 3.7040   (+0.09%)
    #     equity_ulcer_index     1.1281   -> 1.1280   (-0.01%)
    #     equity_max_drawdown    505.31   -> 505.31   (unchanged)
    #     trades                 183      -> 183      (unchanged)
    # Trades and drawdown identical is the load-bearing part: on FX this is a
    # shift of MONEY, not a different trajectory - the paths do not diverge.
    # The SIGN is the one the mechanism predicts: python's no-loss level sat
    # BELOW the tester's, so matching the terminal earns slightly more.
    "net_profit": 677.83, "equity_max_drawdown": 505.31,
    "equity_recovery_factor": 1.3414, "equity_ulcer_index": 1.128,
    "equity_martin_ratio": 600.8892, "expected_payoff": 3.704,
    "trades": 183,
}

cfg_path = os.path.join(ROOT, "scripts", "_determinism_cfg.json")
with open(cfg_path, "w") as f:
    json.dump(CFG, f)

cmd = [
    sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
    cfg_path, "EURUSD", "2025-01-01", "2025-06-01",
    "--reference-deposit", "10000", "--grace-period-days", "21",
    "--direction", "both",
    "--check-stop-out", "--account-leverage", "500",
    "--stop-out-level-percent", "50.0", "--truncate-at-stop-out",
    "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
]
print("running:", " ".join(cmd), flush=True)
res = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=3600)
if res.returncode != 0:
    print(res.stderr[-3000:])
    raise SystemExit(f"worker failed rc={res.returncode}")

payload = json.loads(res.stdout.strip().splitlines()[-1])
m = payload["metrics"]
print(f"peak_memory_mb={payload.get('peak_memory_mb')}  "
      f"tick_count={payload.get('tick_count')}  "
      f"elapsed_sec={payload.get('elapsed_sec')}")

# T-241 (07.09.2026): the TAPE is checked before the engine. A worktree that
# re-downloaded EURUSD got a tape truncated at 2025-04-30 (the terminal's
# monthly .tkc boundary): 10 825 483 ticks instead of 14 984 349, drawdown
# identical to the reference and profit/trades 23% short - three hours were
# spent suspecting the engine. The reference was anchored on exactly this
# tick count; a different count means a different tape, and nothing the
# numbers below say is about the engine.
EXPECTED_TICKS = 14_984_349
got_ticks = int(payload.get("tick_count") or 0)
if got_ticks != EXPECTED_TICKS:
    print(f"ЛЕНТА НЕ ТА: тиков {got_ticks}, эталон снят на {EXPECTED_TICKS} "
          f"(EURUSD 2025-01-01..2025-06-01 из покрывающего окна главного кэша). "
          f"Сначала лента, потом движок: числа ниже про ленту, не про ядро.")
    raise SystemExit(3)

failures = []
for k, want in EXPECTED.items():
    got = m.get(k)
    ok = got is not None and round(float(got), 4) == round(want, 4)
    print(f"  {k}: got={got} want={want} {'OK' if ok else 'MISMATCH'}")
    if not ok:
        failures.append(k)
so = (payload.get("stop_out") or {}).get("outcome", {})
print(f"  stopped_out: got={so.get('stopped_out')} want=False "
      f"{'OK' if so.get('stopped_out') is False else 'MISMATCH'}")
if so.get("stopped_out") is not False:
    failures.append("stopped_out")

if failures:
    raise SystemExit(f"DETERMINISM GATE FAILED: {failures} - do NOT relaunch the campaign")

# T-600 E8 (18.10.2026): everything above is ONE config with FLAT lots (mult_stop 2 freezes the multiplier before MultStart 3 starts it), judged on the fast engine alone. The slow reference
# engine against the fast one on the lot shapes the lab has started to use - a negative tier slope, a lot that shrinks to zero volume, mult_type min_order, an uncapped ladder, a capped growing
# one - runs here on one day of the same tape (scripts/lot_shape_parity.py: four drivers, cycle lists equal field for field, and every shape must reach its rule or the check says so).
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import lot_shape_parity  # noqa: E402

_parity_failures = lot_shape_parity.run_gate()
if _parity_failures:
    raise SystemExit(f"DETERMINISM GATE FAILED: slow-versus-fast parity of the lot shapes, {_parity_failures} failure(s) listed above - do NOT relaunch the campaign")
print("\nDETERMINISM GATE PASSED - safe to relaunch v4 on optimized code")
