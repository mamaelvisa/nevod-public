# -*- coding: utf-8 -*-
"""Standalone, DATA-FREE demonstration of the Nevod engine's two headline
claims, built for the PUBLIC mirror (nevod-public) which carries no
tick_cache/, no run_catalog/ and no MT5:

  1. ENGINE PARITY: the slow reference engine (tick_core.TickGridEngine)
     and the fast vectorized engine (tick_core_fast.VectorizedTickGridEngine)
     produce the same trades and the same 7 gate metrics on the same tape.
  2. DETERMINISM: every run of this script produces the same numbers.

The script generates its own synthetic EURUSD-like tick tape with a fixed
numpy seed (no network, no cache, no broker, no farm): a regime-switching
geometric random walk on the mid price, 5-digit rounding, realistic
2..12-point spreads, irregular 0.25..0.85 s tick spacing over ~3 trading
days (Mon 00:05 .. Thu ~01:20 server time, so both swap double-nights AND
the Wednesday-night triple rollover are exercised).

Both engines are driven by their EA-faithful interleaved drivers
(tick_core.run_interleaved / tick_core_fast_interleaved.run_interleaved_fast)
- one shared account, the SELL side processed before the LONG side on every
tick, shared spread/vol cooldown timers - exactly like the real bot. The
config is a plain Setka grid built through SupervisorConfig
(config.py) and converted with SupervisorConfig.static_engine_settings()
(the config's own values, no ADX/ATR schedule - see the caveat below),
validated with SupervisorConfig.validate(). Costs follow the "full"
A/B-vs-tester recipe (ENGINE_PARITY.md): swap AND commission from the
hardcoded BrokerR-ECN EURUSD SymbolSpec fallback, zero execution delay.

WHAT IS COMPARED (the honest wording of "bit-for-bit"):

  * cycle lists (both sides): direction, levels, closed, open/close time,
    profit and lifetime compared field-for-field with == (the same contract
    as tests/test_tick_core_fast_interleaved.py) - this is a BIT-EXACT check
    of the trade book;
  * the 7 gate metrics: round(x, 4) equality - the SAME rule the real
    determinism gate uses (scripts/verify_engine_determinism.py). The four
    equity-curve metrics carry the one known ~1e-13 float-expression gap
    between the engines' floating-curve recorders (per-order sums vs the
    analytic segment form, see tests/test_tick_core_fast_interleaved.py),
    which is why the gate's own tolerance for them is a rounding, not ==.

WHAT IS NOT COMPARED (caveats, by design):

  * the ADX/vol_ratio supervisor schedule (build_schedule_rows) - the demo
    runs static mode, so the adaptive layer is out of scope for parity here;
  * the post-hoc broker stop-out detector (detect_stop_out_streaming) and
    account guards - not part of the 7 gate metrics;
  * per-tick floating-curve values are NOT bit-compared for the reason above;
  * determinism is demonstrated by running the script twice and diffing the
    output (the tape checksum is printed so the two runs are provably the
    same tape).

Only python_bridge/ + numpy/pandas are used; the script never opens
tick_cache/, run_catalog/ or any MT5 module.

Usage:
    python -X utf8 scripts/demo_verification.py          # canonical run
    python -X utf8 scripts/demo_verification.py --ticks 100000   # faster CI slice

Exit code 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import report, symbol_spec  # noqa: E402
from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.engine.equity import equity_metrics_streaming  # noqa: E402
from python_bridge.engine.fills import ExecutionDelayModel  # noqa: E402
from python_bridge.engine.tick_core import (  # noqa: E402
    GateTimers,
    TickGridEngine,
    run_interleaved,
)
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine  # noqa: E402
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast  # noqa: E402

# ---------------------------------------------------------------------------
# The synthetic tape (deterministic: fixed seed, PCG64)
# ---------------------------------------------------------------------------
SEED = 20261202
TAPE_TICKS = 480_000          # tuned for <= ~60 s total on one core
TAPE_START = "2025-01-06T00:05:00"   # Monday, inside the FX trade session
GAP_LO, GAP_HI = 0.25, 0.85   # seconds between ticks (mean ~0.55 s)
SIGMA_CALM, SIGMA_ACTIVE = 1.0e-5, 7.0e-5   # per-tick log-return sigma
REGIME_SWITCH_P = 0.0004      # per-tick probability of a vol-regime flip
START_PRICE = 1.10
SPREAD_PTS = np.array([2, 3, 5, 12])         # points (1 point = 1e-5)
SPREAD_PROB = np.array([0.70, 0.22, 0.05, 0.03])

# ---------------------------------------------------------------------------
# The grid config (a plain Setka v1.43 ladder, both sides)
# ---------------------------------------------------------------------------
DEPOSIT = 10_000.0
LEVERAGE = 500
PIP, CONTRACT = 0.0001, 100_000.0           # EURUSD: 5 digits, 100k/lot

#: The 7 metrics the real determinism gate compares
#: (scripts/verify_engine_determinism.py EXPECTED dict).
GATE_METRICS = (
    "net_profit", "equity_max_drawdown", "equity_recovery_factor",
    "equity_ulcer_index", "equity_martin_ratio", "expected_payoff", "trades",
)


def make_tape(n: int, seed: int = SEED) -> pd.DataFrame:
    """The tick DataFrame the engines actually eat: columns time/bid/ask,
    strictly increasing datetime64[ns] times, 5-digit-rounded prices."""
    rng = np.random.default_rng(seed)

    gaps_s = rng.uniform(GAP_LO, GAP_HI, n)
    offs_ns = np.cumsum(np.round(gaps_s * 1e9)).astype(np.int64)
    t0_ns = np.datetime64(TAPE_START, "ns").astype("int64")
    times = (t0_ns + offs_ns).astype("datetime64[ns]")

    # deterministic vol regimes: flip state at each switch event (the
    # inter-switch gaps are geometric, so regimes last ~minutes to hours)
    switch = rng.random(n) < REGIME_SWITCH_P
    active = np.cumsum(switch.astype(np.int64)) % 2 == 1
    sigma = np.where(active, SIGMA_ACTIVE, SIGMA_CALM)

    log_ret = rng.normal(0.0, 1.0, n) * sigma
    mid = START_PRICE * np.exp(np.cumsum(log_ret))

    spread_pts = rng.choice(SPREAD_PTS, size=n, p=SPREAD_PROB)
    half = spread_pts * 0.5e-5
    bid = np.round(mid - half, 5)
    ask = np.round(mid + half, 5)
    return pd.DataFrame({"time": times, "bid": bid, "ask": ask})


def tape_checksum(ticks: pd.DataFrame) -> str:
    """SHA-256 over the raw tick arrays - the run-to-run identity proof."""
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(ticks["time"].values).astype("int64").tobytes())
    h.update(np.ascontiguousarray(ticks["bid"].values).tobytes())
    h.update(np.ascontiguousarray(ticks["ask"].values).tobytes())
    return h.hexdigest()[:16]


def build_config() -> SupervisorConfig:
    """The canonical grid, through SupervisorConfig, validated."""
    cfg = SupervisorConfig(
        symbol="EURUSD",
        # static mode: the demo compares the engines, not the ADX/ATR
        # supervisor layer - say so honestly instead of leaving defaults
        use_adx_gate=False,
        use_probe=False,
        grid_step_base_pips_buy=16, grid_step_base_pips_sell=16,
        take_proffit_base_pips_buy=18, take_proffit_base_pips_sell=18,
        multi_lots_factor_base_buy=1.35, multi_lots_factor_base_sell=1.35,
        mult_stop_base_buy=0, mult_stop_base_sell=0,          # uncapped growth...
        max_lot_base_buy=5.0, max_lot_base_sell=5.0,          # ...bounded by the cap
        max_open_orders_base_buy=15, max_open_orders_base_sell=15,
    )
    problems = cfg.validate()
    if problems:
        raise SystemExit("demo_verification: SupervisorConfig failed validate(): "
                         + "; ".join(problems))
    return cfg


def build_pair(engine_cls, cfg: SupervisorConfig, spec: "symbol_spec.SymbolSpec",
               final_stop) -> tuple:
    """One (short, long) engine pair sharing GateTimers - the full recipe:
    swap + commission + trade-session windows, zero delay (run_interleaved
    requires delay 0/0, and the tester-comparable recipe uses 0/0 anyway)."""
    gates = GateTimers()
    kw = dict(
        pip_size=PIP,
        contract_size=CONTRACT,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        account_leverage=LEVERAGE,
        margin_hedged=spec.margin_hedged,
        swap_settings=spec.swap_settings(),
        commission_settings=spec.commission_settings(),
        trade_closed_windows=symbol_spec.trade_closed_windows(spec),
        shared_gates=gates,
    )
    short = engine_cls(cfg.static_engine_settings("sell", final_stop), is_buy=False, **kw)
    long = engine_cls(cfg.static_engine_settings("buy", final_stop), is_buy=True, **kw)
    return short, long


def run_book(engine_cls, driver, cfg, spec, ticks, final_stop):
    """One full both-sides run on the tape. Returns engines, cycles, elapsed."""
    short, long = build_pair(engine_cls, cfg, spec, final_stop)
    t0 = time.perf_counter()
    short_cycles, long_cycles = driver(
        short, long, ticks,
        account_guards=None, deposit=DEPOSIT,
        stop_out_level_percent=None, ledger_sweep=False,
    )
    elapsed = time.perf_counter() - t0
    return short, long, short_cycles, long_cycles, elapsed


def seven_metrics(long_engine, short_engine, long_cycles, short_cycles, ticks) -> dict:
    """The 7 gate metrics exactly as supervisor_worker computes them:
    equity_metrics_streaming over the full tick timeline + report.compute_metrics."""
    times = ticks["time"].values
    all_cycles = list(long_cycles) + list(short_cycles)
    stream = equity_metrics_streaming(times, long_engine, short_engine,
                                      all_cycles, DEPOSIT)
    m = report.compute_metrics(all_cycles, reference_deposit=DEPOSIT,
                               equity_stream=stream)
    return {k: m[k] for k in GATE_METRICS}


def bit_compare(s_short, s_long, sc, lc, f_short, f_long, fc, flc) -> list:
    """Field-for-field == of the trade books (tests/test_tick_core_fast_
    interleaved.py's own contract). Returns a list of problem lines."""
    problems = []
    for side, slow_eng, fast_eng, slow_cycles, fast_cycles in (
            ("long", s_long, f_long, lc, flc),
            ("short", s_short, f_short, sc, fc)):
        if [(o.open_time, o.open_price, o.lot, o.lvl) for o in slow_eng.orders] != \
           [(o.open_time, o.open_price, o.lot, o.lvl) for o in fast_eng.orders]:
            problems.append("%s: final open-order lists differ" % side)
        if len(slow_cycles) != len(fast_cycles):
            problems.append("%s: cycle count %d (slow) != %d (fast)"
                            % (side, len(slow_cycles), len(fast_cycles)))
            continue
        for i, (s, f) in enumerate(zip(slow_cycles, fast_cycles)):
            if (s.direction, s.levels, s.closed, s.open_time, s.close_time) != \
               (f.direction, f.levels, f.closed, f.open_time, f.close_time):
                problems.append("%s cycle %d: identity differs" % (side, i))
                continue
            if s.profit != f.profit:
                problems.append("%s cycle %d: profit %.17g (slow) != %.17g (fast)"
                                % (side, i, s.profit, f.profit))
            if s.lifetime_hours != f.lifetime_hours:
                problems.append("%s cycle %d: lifetime_hours differ" % (side, i))
        if slow_eng.realized_total != fast_eng.realized_total:
            problems.append("%s: realized_total %.17g (slow) != %.17g (fast)"
                            % (side, slow_eng.realized_total, fast_eng.realized_total))
    return problems


def cfg_line(cfg: SupervisorConfig) -> str:
    return ("symbol=%s step=%dp take=%dp mult=%.2f mult_stop=%d max_lot=%.1f "
            "max_open=%d sides=both tp=%s gap=%s costs=swap+commission "
            "delay=0/0 deposit=%.0f leverage=%d closed=[00:00-00:05,23:55-24:00]"
            % (cfg.symbol,
               cfg.grid_step_base_pips_buy, cfg.take_proffit_base_pips_buy,
               cfg.multi_lots_factor_base_buy, cfg.mult_stop_base_buy,
               cfg.max_lot_base_buy, cfg.max_open_orders_base_buy,
               cfg.tp_type_base_buy, cfg.gap_control,
               DEPOSIT, LEVERAGE))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ticks", type=int, default=TAPE_TICKS,
                    help="tape size (default %d); any value is deterministic" % TAPE_TICKS)
    a = ap.parse_args(argv)

    t_all = time.perf_counter()

    cfg = build_config()
    # The EURUSD broker constants: SymbolSpec built from the SAME dict
    # symbol_spec.load("EURUSD") falls back to, but constructed directly so
    # the demo never stats the tick_cache directory at all.
    spec = symbol_spec.SymbolSpec(**symbol_spec._EURUSD_FALLBACK)

    t0 = time.perf_counter()
    ticks = make_tape(a.ticks)
    t_tape = time.perf_counter() - t0
    final_stop = ticks["time"].values[-1]

    print("== Nevod engine-parity demo (self-contained: synthetic tape, no tick_cache / MT5) ==")
    print("tape    : %d ticks, %s .. %s, seed=%d, sha256=%s"
          % (len(ticks), str(ticks['time'].values[0])[:19],
             str(ticks['time'].values[-1])[:19], SEED, tape_checksum(ticks)))
    print("config  : %s" % cfg_line(cfg))

    s_short, s_long, sc, lc, t_slow = run_book(
        TickGridEngine, run_interleaved, cfg, spec, ticks, final_stop)
    print("engines : slow (tick_core.run_interleaved) done in %.2f s" % t_slow)

    f_short, f_long, fc, flc, t_fast = run_book(
        VectorizedTickGridEngine, run_interleaved_fast, cfg, spec, ticks, final_stop)
    print("engines : fast (tick_core_fast_interleaved.run_interleaved_fast) done in %.2f s" % t_fast)

    t0 = time.perf_counter()
    slow_m = seven_metrics(s_long, s_short, lc, sc, ticks)
    fast_m = seven_metrics(f_long, f_short, flc, fc, ticks)
    t_metrics = time.perf_counter() - t0

    bit_problems = bit_compare(s_short, s_long, sc, lc, f_short, f_long, fc, flc)
    n_long, n_short = len(lc), len(sc)
    print("cycles  : long %d / short %d per engine; trade books bit-identical: %s"
          % (n_long, n_short, "YES" if not bit_problems else "NO"))
    if bit_problems:
        for p in bit_problems:
            print("  BIT FAIL: " + p)

    # sanity: the demo must actually trade a real ladder, or the comparison
    # is a comparison of two flat accounts (a degenerate "pass"). Per-side
    # minimums are NOT required (a short --ticks slice can legitimately end
    # with one side yet to close its first cycle); the canonical 480k tape
    # closes cycles on both sides.
    depth = max([c.levels for c in lc + sc + flc + fc] or [0])
    closed_long = sum(1 for c in lc if c.closed)
    closed_short = sum(1 for c in sc if c.closed)
    degenerate = not (closed_long + closed_short >= 2 and depth >= 5)

    print("metric                     slow           fast           verdict (rule: round4)")
    print("-" * 78)
    metric_fail = []
    for k in GATE_METRICS:
        sv, fv = slow_m[k], fast_m[k]
        ok = round(float(sv), 4) == round(float(fv), 4)
        if not ok:
            metric_fail.append(k)
        if k == "trades":
            print("  %-24s %-14d %-14d %s" % (k, sv, fv, "OK" if ok else "FAIL"))
        elif k in ("net_profit", "equity_max_drawdown"):
            print("  %-24s %-14.2f %-14.2f %s" % (k, sv, fv, "OK" if ok else "FAIL"))
        else:
            print("  %-24s %-14.4f %-14.4f %s" % (k, sv, fv, "OK" if ok else "FAIL"))

    print("deepest basket: %d knees; closed cycles: long %d / short %d"
          % (depth, closed_long, closed_short))
    print("elapsed : tape %.2f s | slow %.2f s | fast %.2f s | metrics %.2f s | total %.2f s"
          % (t_tape, t_slow, t_fast, t_metrics, time.perf_counter() - t_all))

    fails = list(metric_fail)
    if bit_problems:
        fails.append("trade-book bit-compare")
    if degenerate:
        fails.append("degenerate tape/config (closed long %d, closed short %d, deepest %d knees)"
                     % (closed_long, closed_short, depth))

    if fails:
        print("VERDICT: FAIL  (%s)" % "; ".join(fails))
        return 1
    print("VERDICT: PASS  (slow == fast on all 7 gate metrics + bit-identical trade books)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
