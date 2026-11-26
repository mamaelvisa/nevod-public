# -*- coding: utf-8 -*-
"""Single-config SLOW-engine run for the fast->slow feature (#28/#29, 2026-07-25).

Given a catalog run_id, reconstruct its SupervisorConfig and run it on the SLOW
REFERENCE engine (basket_builder.build_legs_from_configs -> engine.portfolio.
run_portfolio, i.e. TickGridEngine, NOT the fast vectorized engine), then print a
JSON payload {run_id, symbol, metrics(+cycles+hourly_curves)} as the LAST stdout
line. The batch driver (scripts/slow_verify.py) runs many of these in a parallel
pool and persists each as an engine="python_slow" test_run so the Отчёт chart
(balance/equity from cycles+hourly_curves) and a trades table work off the slow
reference numbers. Mirrors loadtest/supervisor_worker.main()'s print-JSON
contract; reads the same on-disk tick cache (require_cache=True, no MT5 connect).
"""
import argparse
import dataclasses
import json
import sys
from datetime import datetime

from python_bridge import report
from python_bridge.basket_builder import build_legs_from_configs
from python_bridge.basket_seismo import joint_cycles, joint_hourly_curves
from python_bridge.catalog.store import RunCatalog
from python_bridge.config import SupervisorConfig
from python_bridge.engine.orders import cycle_to_dict
from python_bridge.engine.portfolio import run_portfolio


def job_spec(catalog_dir: str, run_id: str) -> dict:
    """The catalog-independent job description {run_id, symbol, config} - the
    unit a REMOTE machine can execute without any access to the local catalog
    (2026-07-26 remote slow_verify: the sqlite catalog never leaves this box;
    only specs travel out and payloads travel back)."""
    cat = RunCatalog(catalog_dir)
    try:
        doc = cat.get_document(run_id)
        if not doc:
            return {"run_id": run_id, "error": "run_id not found in catalog"}
        return {"run_id": run_id, "symbol": doc.get("symbol"),
                "config": doc.get("config") or {}}
    finally:
        try:
            cat.close()
        except Exception:  # noqa: BLE001
            pass


def run_slow_from_spec(spec: dict, date_from: datetime, date_to: datetime,
                       deposit: float = 10000.0, leverage: int = 500) -> dict:
    """Run one spec (see job_spec) on the SLOW engine - pure compute against
    the local-to-this-machine tick cache, no catalog involved. Returns the
    payload dict (metrics with cycles+hourly_curves folded in, ready for
    add_test_result). Raises on a genuinely bad config/window."""
    run_id, symbol = spec["run_id"], spec["symbol"]
    fields = {f.name for f in dataclasses.fields(SupervisorConfig)}
    cfg = SupervisorConfig(symbol=symbol,
                           **{k: v for k, v in (spec.get("config") or {}).items() if k in fields})
    legs = build_legs_from_configs({symbol: cfg}, date_from, date_to, leverage=leverage,
                                   collect_float_curve=True, enable_costs=True, require_cache=True)
    results = run_portfolio(legs, deposit=deposit)
    jc = joint_cycles(results)
    metrics = report.compute_metrics(jc, reference_deposit=deposit)
    metrics["cycles"] = [cycle_to_dict(c) for c in jc]
    try:
        metrics["hourly_curves"] = joint_hourly_curves(legs)  # needs collect_float_curve=True
    except Exception as e:  # noqa: BLE001 - chart still works off balance/cycles without it
        metrics["hourly_curves_error"] = repr(e)
    return {"run_id": run_id, "symbol": symbol, "metrics": metrics}


def run_slow(catalog_dir: str, run_id: str, date_from: datetime, date_to: datetime,
             deposit: float = 10000.0, leverage: int = 500) -> dict:
    """Reconstruct + run one catalog config on the SLOW engine; return the
    payload dict. Local convenience wrapper: job_spec + run_slow_from_spec."""
    spec = job_spec(catalog_dir, run_id)
    if spec.get("error"):
        return spec
    return run_slow_from_spec(spec, date_from, date_to, deposit=deposit, leverage=leverage)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog_dir", help="catalog dir, or '-' in --spec mode")
    ap.add_argument("run_id", help="run id, or '-' in --spec mode")
    ap.add_argument("date_from", help="YYYY-MM-DD")
    ap.add_argument("date_to", help="YYYY-MM-DD")
    ap.add_argument("--spec", default=None,
                    help="path to a job_spec JSON - the catalog-free REMOTE mode; "
                         "pass '-' '-' for the two positionals then")
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--leverage", type=int, default=500)
    a = ap.parse_args()
    rid = a.run_id or "?"
    try:
        d_from = datetime.strptime(a.date_from, "%Y-%m-%d")
        d_to = datetime.strptime(a.date_to, "%Y-%m-%d")
        if a.spec:
            with open(a.spec, encoding="utf-8") as f:
                spec = json.load(f)
            rid = spec.get("run_id", "?")
            payload = run_slow_from_spec(spec, d_from, d_to,
                                         deposit=a.deposit, leverage=a.leverage)
        elif a.catalog_dir != "-" and a.run_id != "-":
            payload = run_slow(a.catalog_dir, a.run_id, d_from, d_to,
                               deposit=a.deposit, leverage=a.leverage)
        else:
            payload = {"run_id": rid, "error": "need either --spec or catalog_dir+run_id"}
    except Exception as e:  # noqa: BLE001 - report as payload, not a crash, so the pool records it
        payload = {"run_id": rid, "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(payload, default=str), flush=True)  # LAST line = the batch driver parses this
    return 0 if "error" not in payload else 1


if __name__ == "__main__":
    raise SystemExit(main())
