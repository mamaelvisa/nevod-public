# -*- coding: utf-8 -*-
"""Non-ADX MT5 verification (handoff task, 2026-07-28): for given catalog
run_ids - run python legs with the ADX gate ON and OFF on the STANDARD
verification window (the same 2025-01-01..2025-06-01 verify_catalog_run
uses), dispatch the real MT5 pass (inherently gate-less: release5 has no
supervisor gate), and lay the three profits side by side. Expectation:
MT5 ~= python-OFF (per-trade criterion), MT5 != python-ON by the gate's
cut. A big MT5-vs-OFF gap = engine parity problem -> bug-hunt escalation.

    python -X utf8 scripts/verify_nonadx.py <run_id> [...] --catalog run_catalog/<NAME>
"""
# netprofit:ok - сверка с MT5 по одной и той же величине с обеих сторон.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DATE_FROM, DATE_TO, GRACE = datetime(2025, 1, 1), datetime(2025, 6, 1), 90
AGENT_LOGS = r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs"


def _log(msg: str) -> None:
    print(f"[nonadx {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _py_leg(cfg_dict: dict, gate: bool) -> dict:
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    cfg = dict(cfg_dict)
    cfg["use_adx_gate"] = gate
    res = run_one_trial(cfg, "EURUSD", DATE_FROM, DATE_TO,
                        grace_period_days=GRACE,
                        check_stop_out=True, truncate_at_stop_out=True,
                        use_ledger_sweep=True, enable_swap=True,
                        enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                        account_leverage=500)
    m = res.get("metrics", res)
    return {"profit": m.get("net_profit"), "trades": m.get("trades"),
            "recf": m.get("equity_recovery_factor")}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_ids", nargs="+")
    ap.add_argument("--catalog", required=True)
    args = ap.parse_args()

    rows = []
    for rid in args.run_ids:
        card = next(iter(glob.glob(os.path.join(args.catalog, f"*_{rid}.json"))), None)
        if not card:
            _log(f"{rid}: card not found - skipped")
            continue
        cfg = json.load(open(card, encoding="utf-8"))["config"]

        _log(f"{rid}: python leg ADX ON ...")
        on = _py_leg(cfg, True)
        _log(f"{rid}: ON  {on}")
        _log(f"{rid}: python leg ADX OFF ...")
        off = _py_leg(cfg, False)
        _log(f"{rid}: OFF {off}")

        _log(f"{rid}: MT5 pass (verify_catalog_run, standard window) ...")
        p = subprocess.run([sys.executable, "-X", "utf8",
                            os.path.join(ROOT, "scripts", "verify_catalog_run.py"),
                            rid, "--catalog", args.catalog],
                           capture_output=True, text=True, timeout=2400, cwd=ROOT)
        mt5 = None
        m = re.search(r"REAL MT5 : (\{.*\})", p.stdout or "")
        if m:
            try:
                mt5 = json.loads(m.group(1).replace("'", '"'))
            except json.JSONDecodeError:
                mt5 = {"raw": m.group(1)}
        _log(f"{rid}: MT5 {mt5}")
        if mt5 is None:
            _log(f"{rid}: MT5 pass FAILED, stdout tail: {(p.stdout or '')[-400:]} "
                 f"stderr tail: {(p.stderr or '')[-400:]}")
        try:
            newest = max(glob.glob(os.path.join(AGENT_LOGS, "*.log")), key=os.path.getmtime)
            shutil.copy(newest, os.path.join(ROOT, "scripts", f"_verify_{rid}_agentlog.log"))
        except (ValueError, OSError) as e:
            _log(f"{rid}: agent log snapshot failed: {e}")

        rows.append({"run_id": rid, "py_on": on, "py_off": off, "mt5": mt5})

    print()
    print(f"{'run_id':10} {'pyON':>10} {'pyOFF':>10} {'MT5':>10} {'MT5-OFF gap':>12} {'$/trade':>8}")
    for r in rows:
        mp = (r["mt5"] or {}).get("profit")
        offp, offt = r["py_off"]["profit"], r["py_off"]["trades"] or 1
        gap = (mp - offp) if (mp is not None and offp is not None) else None
        print(f"{r['run_id']:10} {r['py_on']['profit'] or 0:10.2f} {offp or 0:10.2f} "
              f"{mp if mp is not None else float('nan'):10.2f} "
              f"{gap if gap is not None else float('nan'):12.2f} "
              f"{(gap / offt) if gap is not None else float('nan'):8.2f}")
    out = os.path.join(args.catalog, "_nonadx_verify.json")
    json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    _log(f"saved: {out}")


if __name__ == "__main__":
    main()
