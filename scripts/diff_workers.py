# -*- coding: utf-8 -*-
"""Differential safety net for unifying loadtest/supervisor_worker.run_one_trial
and remote/remote_worker.run_one_trial (they have drifted - the static_mode gap
that broke the dispatcher, and the vol/trade-window/... field defaults, are the
same 'two copies diverge' class). Runs BOTH on the same cfg + shared params and
diffs the metrics. A green matrix here is the precondition for extracting one
shared core; after the merge this must stay green.

Only the SHARED param surface is compared (remote lacks supervisor's free-margin/
resume extras). If the common path is byte-identical across the matrix, the merge
= adopt supervisor's superset as canonical + inject env I/O, common path unchanged.

  python -X utf8 scripts/diff_workers.py [SYMBOL] [FROM] [TO]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from datetime import datetime

from python_bridge.loadtest.supervisor_worker import run_one_trial as sup_trial
from python_bridge.remote.remote_worker import run_one_trial as rem_trial
from python_bridge.set_bridge import config_dict_from_set
from python_bridge.config import SupervisorConfig
import dataclasses

SYMBOL = sys.argv[1] if len(sys.argv) > 1 else "EURUSD"
FROM = datetime.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else datetime(2025, 1, 1)
TO = datetime.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else datetime(2025, 2, 1)

# shared kwargs both run_one_trial accept
_COMMON = dict(reference_deposit=10000.0, grace_period_days=0, direction="both",
               check_stop_out=True, account_leverage=500, stop_out_level_percent=50.0,
               truncate_at_stop_out=False, enable_swap=True, enable_commission=True,
               delay_min_ms=0, delay_max_ms=0, use_interleaved=True)

_KEYS = ["net_profit", "net_profit_liquidation", "trades", "withdrawn_profit",
         "stop_out", "max_drawdown", "recovery_factor"]


def _cfg_static() -> dict:
    c = config_dict_from_set(os.path.join(ROOT, "sets", "Сеты с рабочего стола",
                                          "eurusd_test.set"), SYMBOL)
    c["candles_for_open_first_order"] = 0
    c.pop("symbol", None)
    return c


def _cfg_adaptive() -> dict:
    # a plain from-scratch SupervisorConfig (adaptive schedule path, use_adx_gate
    # default True) - exercises the COMMON schedule branch both workers share
    c = dataclasses.asdict(SupervisorConfig(symbol=SYMBOL, grid_step_base_pips_buy=12,
                                            grid_step_base_pips_sell=12))
    c.pop("symbol", None)
    return c


CASES = [
    ("static+kopilka", _cfg_static(), dict(static_mode=True, use_ledger_sweep=True, conversion_mode="static")),
    ("static+verify",  _cfg_static(), dict(static_mode=True, use_ledger_sweep=False, conversion_mode="static")),
    ("adaptive",       _cfg_adaptive(), dict(static_mode=False, use_ledger_sweep=False, conversion_mode="static")),
]


def _metrics(r):
    return r.get("metrics", r) if isinstance(r, dict) else {}


def main() -> None:
    print(f"diff supervisor vs remote run_one_trial | {SYMBOL} {FROM.date()}..{TO.date()}\n")
    all_ok = True
    for name, cfg, extra in CASES:
        kw = {**_COMMON, **extra}
        s = _metrics(sup_trial(dict(cfg), SYMBOL, FROM, TO, **kw))
        r = _metrics(rem_trial(dict(cfg), SYMBOL, FROM, TO, **kw))
        diffs = [(k, s.get(k), r.get(k)) for k in _KEYS
                 if s.get(k) != r.get(k)
                 and not (isinstance(s.get(k), float) and isinstance(r.get(k), (int, float))
                          and abs(s.get(k) - r.get(k)) < 0.01)]
        mark = "OK " if not diffs else "XX "
        all_ok = all_ok and not diffs
        print(f"  {mark}{name:16s} net_liq sup={s.get('net_profit_liquidation')} rem={r.get('net_profit_liquidation')}")
        for k, sv, rv in diffs:
            print(f"        DIFF {k}: sup={sv!r} rem={rv!r}")
    print("\nCOMMON-PATH", "IDENTICAL - safe to unify" if all_ok else "DIVERGES - reconcile before merge")


if __name__ == "__main__":
    main()
