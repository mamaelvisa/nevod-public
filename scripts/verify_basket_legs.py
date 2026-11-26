# -*- coding: utf-8 -*-
"""Verify the FINAL basket legs (docs/basket/final/*_final.json, per-side
derisk baked in) against the real MT5 tester - the last gate between the
Python backtest and any live run. Per leg: run the Python engine over the
standard verify window, run a real MT5 Tester pass (Model=4, real ticks,
lev 500, deposit 10000) on the SAME derisked config, and report the profit
gap. |gap| > 1.5% is a core bug-hunt escalation (CLAUDE.md); anything under
that means the engine faithfully models this config.

Same precompute + run_backtest_pass path as scripts/verify_catalog_run.py,
but fed the derisked JSON configs directly (they are not catalog runs) and
paired with a fresh Python run over the identical window+flags.

    python -X utf8 scripts/verify_basket_legs.py [USDCAD ...] [--timeout-sec 1200]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import (  # noqa: E402
    SupervisorConfig, TUNABLE_FIELDS,
    candle_filter_tester_inputs, global_tester_inputs, per_side_tester_inputs,
)
from python_bridge.precompute_backtest_overrides import precompute, schedule_path  # noqa: E402
from python_bridge.optimize_supervisor_config import (  # noqa: E402
    run_backtest_pass, _show_terminal_window, _hide_terminal_window,
)
from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402

DATE_FROM, DATE_TO, GRACE_DAYS = datetime(2025, 1, 1), datetime(2025, 6, 1), 90
LEGS = {"USDCAD": "USDCAD_final.json", "GBPUSD": "GBPUSD_final.json",
        "EURCAD": "EURCAD_final.json"}


def _cfg(symbol: str, cfg_dict: dict) -> SupervisorConfig:
    cfg = SupervisorConfig(symbol=symbol, timeframe="H1")
    for field in TUNABLE_FIELDS:
        if field in cfg_dict:
            setattr(cfg, field, cfg_dict[field])
    cfg.use_probe = cfg_dict.get("use_probe", False)
    problems = cfg.validate()
    if problems:
        raise SystemExit(f"{symbol}: config invalid - {'; '.join(problems)}")
    return cfg


def _set_body(symbol: str, final_grid_date: datetime) -> str:
    """The leg's exported .set [TesterInputs] body (all EA inputs, base +
    secondary) plus the pass-critical inputs the .set omits - MaxSpread and
    FinalGridDate default to 5 / an expired date and would silently zero every
    trade. This VERBATIM body is what fixes the harness gap: run_backtest_pass's
    raw_tester_inputs path replaces the whole override block, so the base
    per-side inputs (S_/B_ GridStep/Mult/MultStop/TakeProffit/MaxLotCoef) that
    per_side_tester_inputs never emitted now reach the EA exactly as configured.
    Adaptive (no replay) - the same full-backtest mode run_one_trial uses.

    final_grid_date = DATE_TO (the python window end), NOT tester_to: it is the
    cutoff after which NO NEW grid opens; the grace tail only lets already-open
    grids close. Setting it to tester_to let the EA open fresh grids for two
    extra months (Jul-Aug), so MT5 traded a longer window than python and
    "diverged" -122% - a harness bug, not the engine."""
    path = os.path.join(ROOT, "docs", "basket", "final", f"{symbol}_final.set")
    body = open(path, encoding="utf-8").read().rstrip("\n")
    keys = {ln.split("=", 1)[0] for ln in body.splitlines() if "=" in ln}
    extra = []
    if "MaxSpread" not in keys:
        extra.append("MaxSpread=50")
    if "MaxSpreadStopTradingTimining" not in keys:
        extra.append("MaxSpreadStopTradingTimining=60")
    extra.append(f"FinalGridDate={final_grid_date.strftime('%Y.%m.%d')}")  # always pin
    return body + "\n" + "\n".join(extra)


def verify_leg(symbol: str, cfg_dict: dict, timeout_sec: int) -> dict:
    _cfg(symbol, cfg_dict)  # validate only
    # 1) Python baseline over the exact window + the same flags the basket eval used
    py = run_one_trial(
        cfg_dict, symbol, DATE_FROM, DATE_TO, reference_deposit=10000.0,
        check_stop_out=True, truncate_at_stop_out=True, account_leverage=500,
        stop_out_level_percent=50.0, enable_swap=True, enable_commission=True,
        use_ledger_sweep=False, delay_min_ms=0, delay_max_ms=0)
    pym = py.get("metrics", py) if isinstance(py, dict) else {}
    # Compare on net_LIQ, not net_profit: the MT5 pass runs to the window end
    # with no grace, so the EA force-closes every open grid there - its reported
    # profit is the close-now value = python's net_profit_liquidation. Comparing
    # MT5 to python net_profit (realized only, open floating excluded) mis-reads
    # any config with open underwater grids at the window end as a -100%+ engine
    # divergence when it is really just the net_profit-vs-net_liq gap.
    py_profit = float(pym.get("net_profit_liquidation") or 0.0)
    print(f"[{symbol}] python: net_liq={py_profit:+.1f} "
          f"(net_profit={pym.get('net_profit')}, open_float={pym.get('open_cycle_floating')}) "
          f"trades={pym.get('trades')}", flush=True)

    # 2) real MT5 pass on the VERBATIM .set (adaptive, base inputs included).
    # Same EXACT window as the python run_one_trial baseline (DATE_FROM..DATE_TO,
    # NO grace tail) - the basket eval that produced the headline numbers uses
    # run_one_trial with no grace, so MT5 must trade the identical span or it
    # opens two extra months of grids and "diverges" on window, not engine.
    raw = _set_body(symbol, DATE_TO)
    print(f"[{symbol}] dispatching MT5 pass on verbatim .set "
          f"(Model=4, lev=500, dep=10000, window {DATE_FROM.date()}..{DATE_TO.date()})...",
          flush=True)
    _show_terminal_window()
    try:
        result = run_backtest_pass(
            seq=int(time.time() * 1000), ea_name="release5", symbol=symbol,
            timeframe="H1", date_from=DATE_FROM, date_to=DATE_TO,
            replay_file_name="", deposit=10000.0, currency="USD",
            leverage=500, model=4, max_spread=50,
            final_grid_date=DATE_TO.strftime("%Y.%m.%d"), timeout_sec=timeout_sec,
            raw_tester_inputs=raw,
        )
    finally:
        _hide_terminal_window()

    mt5_profit = float(result.get("profit") or 0.0)
    gap = (mt5_profit - py_profit) / abs(py_profit) * 100 if py_profit else float("nan")
    verdict = "OK" if abs(gap) <= 1.5 else "ESCALATE (>1.5% - core bug-hunt)"
    print(f"[{symbol}] MT5: profit={mt5_profit:+.1f}  |  gap={gap:+.2f}%  -> {verdict}",
          flush=True)
    return {"symbol": symbol, "python_profit": round(py_profit, 1),
            "mt5_profit": round(mt5_profit, 1), "gap_pct": round(gap, 2),
            "mt5_full": result, "verdict": verdict}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("legs", nargs="*", default=list(LEGS),
                    help="which legs (default all 3)")
    ap.add_argument("--timeout-sec", type=int, default=1200)
    args = ap.parse_args()

    results = []
    for symbol in args.legs:
        path = os.path.join(ROOT, "docs", "basket", "final", LEGS[symbol])
        cfg_dict = json.load(open(path, encoding="utf-8"))
        results.append(verify_leg(symbol, cfg_dict, args.timeout_sec))

    print("\n=== BASKET LEG VERIFICATION (window "
          f"{DATE_FROM.date()}..{DATE_TO.date()}) ===")
    for r in results:
        print(f"  {r['symbol']}: python {r['python_profit']:+.0f} vs MT5 "
              f"{r['mt5_profit']:+.0f}  gap {r['gap_pct']:+.2f}%  {r['verdict']}")
    out = os.path.join(ROOT, "docs", "basket", "mt5_verify.json")
    json.dump(results, open(out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"-> {out}")


if __name__ == "__main__":
    main()
