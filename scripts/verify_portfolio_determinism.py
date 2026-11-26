# -*- coding: utf-8 -*-
"""Determinism gate for the PORTFOLIO/interleaved driver (task #64,
2026-07-17) - the sibling of verify_engine_determinism.py, which only
covers the sequential/fast single-symbol path and therefore could not
catch a regression in run_portfolio()'s cross-leg machinery (shared
margin/equity, ConversionFeed bid/ask re-marking, per-night swap rates -
exactly the 2026-07-16 task #58/#60 fix surface).

Basket: EURUSD (no conversion - the plain leg) + GBPJPY (JPY profit
currency - every ConversionFeed path live: continuous USDJPY re-marking
with the live-verified is_buy XOR inverse bid/ask rule, margin
conversion, swap_usd_by_night with the per-night rate lookup). Window/
flags mirror the single-engine gate's recipe: 2025-01-01..2025-06-01
judged, grace 21, $10k, 1:500, SO 50%, costs ON, no ledger sweep, zero
delay. Both configs are SupervisorConfig defaults pinned per-symbol -
fixed inputs, fully deterministic.

EXPECTED values are anchored to the first verified run (2026-07-17,
run-to-run reproducibility proven by executing the basket twice in one
process and requiring bit-identical metrics before the anchor was ever
written down). Re-anchor ONLY after an intentional, understood engine
change - same discipline as verify_engine_determinism.py's own header.
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from datetime import datetime  # noqa: E402

from python_bridge.basket_builder import build_legs_from_configs  # noqa: E402
from python_bridge.basket_seismo import joint_cycles  # noqa: E402
from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.engine.portfolio import run_portfolio  # noqa: E402
from python_bridge.report import compute_metrics  # noqa: E402

DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 6, 1)
DEPOSIT = 10_000.0

# Anchored 2026-07-17 (see module docstring). Cycle-ledger metrics only -
# no float curve is collected (compute_metrics gets no equity_stream, so
# the equity_* family is None here by construction; the CYCLE-level
# ledger is what a cross-leg regression would corrupt first anyway, and
# skipping curve collection roughly halves the gate's runtime/memory).
EXPECTED: dict = {
    # anchored 2026-07-17, run-to-run bit-identical proven first
    "net_profit": 5066.59,
    "expected_payoff": 5.1542,
    "trades": 983,
    "balance_max_drawdown_abs": 0.0,
}
EXPECTED_LEGS: dict = {
    "EURUSD": {"cycles": 218, "stopped_out_at": ""},
    "GBPJPY": {"cycles": 765, "stopped_out_at": ""},
}

CHECK_KEYS = ("net_profit", "expected_payoff", "trades", "balance_max_drawdown_abs")


def run_basket() -> tuple[dict, dict]:
    configs = {
        "EURUSD": SupervisorConfig(symbol="EURUSD"),
        "GBPJPY": SupervisorConfig(symbol="GBPJPY"),
    }
    legs = build_legs_from_configs(configs, DATE_FROM, DATE_TO,
                                    leverage=500, grace_period_days=21,
                                    enable_costs=True, collect_float_curve=False)
    results = run_portfolio(legs, deposit=DEPOSIT, stop_out_level_percent=50.0,
                            ledger_sweep=False)
    metrics = compute_metrics(joint_cycles(results), reference_deposit=DEPOSIT)
    # run_portfolio returns (short_cycles, long_cycles) tuples in LEG
    # order; stopped_out_at lives on the engines (its own docstring)
    per_leg = {}
    for leg, (short_cycles, long_cycles) in zip(legs, results):
        per_leg[leg.symbol] = {
            "cycles": len([c for c in (short_cycles + long_cycles) if c.closed]),
            "stopped_out_at": str(leg.short_engine.stopped_out_at
                                   or leg.long_engine.stopped_out_at or ""),
        }
    return metrics, per_leg


def main() -> None:
    print(f"portfolio gate: EURUSD+GBPJPY {DATE_FROM.date()}..{DATE_TO.date()} "
          f"deposit={DEPOSIT} leverage=500 SO=50 costs=on sweep=off", flush=True)
    # ДВА ПРОХОДА, И КАЖДЫЙ ОБЪЯВЛЯЕТСЯ ВСЛУХ. До 18.09 ворота молчали от старта до
    # вердикта, а проход тут стоит около сорока минут одного ядра - то есть работающие
    # ворота и зависшие выглядели для наблюдателя ОДИНАКОВО, и отличить их можно было
    # только таблицей процессов. Это здешний именованный класс отказа (INFRA_LESSONS,
    # "молчание неотличимо от спокойствия"), и стоит он одной строки.
    t0 = time.time()
    m1, legs1 = run_basket()
    print("  проход 1 из 2 готов за %.0f с (сделок %s)"
          % (time.time() - t0, m1.get("trades")), flush=True)
    t1 = time.time()
    m2, legs2 = run_basket()
    print("  проход 2 из 2 готов за %.0f с (сделок %s)"
          % (time.time() - t1, m2.get("trades")), flush=True)

    # run-to-run determinism INSIDE this invocation first - a flaky basket
    # must never get numbers anchored at all
    diffs = [k for k in CHECK_KEYS if m1.get(k) != m2.get(k)]
    if diffs or legs1 != legs2:
        for k in diffs:
            print(f"  RUN-TO-RUN MISMATCH {k}: {m1.get(k)} vs {m2.get(k)}")
        if legs1 != legs2:
            print(f"  RUN-TO-RUN per-leg mismatch: {legs1} vs {legs2}")
        raise SystemExit("PORTFOLIO GATE FAILED: the basket is not even run-to-run deterministic")

    print("  run-to-run: bit-identical across two in-process runs OK")
    for symbol, info in legs1.items():
        print(f"  leg {symbol}: cycles={info['cycles']} stopped_out_at={info['stopped_out_at'] or '-'}")

    if not EXPECTED:
        print("\nNO ANCHOR YET - values from this run (paste into EXPECTED/EXPECTED_LEGS):")
        for k in CHECK_KEYS:
            v = m1.get(k)
            print(f'    "{k}": {v},')
        print(f"  EXPECTED_LEGS = {legs1!r}")
        raise SystemExit("PORTFOLIO GATE UNANCHORED - anchor EXPECTED first")

    failures = []
    for k, want in EXPECTED.items():
        got = m1.get(k)
        ok = got is not None and round(float(got), 4) == round(float(want), 4)
        print(f"  {k}: got={got} want={want} {'OK' if ok else 'MISMATCH'}")
        if not ok:
            failures.append(k)
    if EXPECTED_LEGS and legs1 != EXPECTED_LEGS:
        print(f"  per-leg: got={legs1} want={EXPECTED_LEGS} MISMATCH")
        failures.append("per_leg")

    if failures:
        raise SystemExit(f"PORTFOLIO DETERMINISM GATE FAILED: {failures}")
    print("\nPORTFOLIO DETERMINISM GATE PASSED")


if __name__ == "__main__":
    main()
