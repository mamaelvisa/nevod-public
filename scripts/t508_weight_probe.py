# -*- coding: utf-8 -*-
"""T-508: does the side-weight ESTIMATE hold for a weight that is not 0 or 1? One pair, one weight, on the farm, on OUR tape.

The side-off estimate of scripts/t508_floor_levers.py was measured EXACT against real arms on three USDJPY windows (30.09-01.10): the two
sides of the engine do not interact, so a run with a side off equals the control run with that side's curves removed. A lot WEIGHT other than
0 and 1 adds what switching a side off does not have: the martingale's lots are rounded to the broker's step and capped, so the estimate
(floating, margin and profits scale linearly with the lot) can drift. This probe dispatches the champion's control arm and ONE arm with a side
lot multiplied, on the farm, into a scratch catalog (run_catalog/T508_WEIGHT_PROBE), and compares the arm's money with the estimate computed
from the control arm's curves for the same weights.

    python -X utf8 scripts/t508_weight_probe.py --symbol USDCAD --side buy --mult 2          # buy lot x2 = direction (2, 1)
    python -X utf8 scripts/t508_weight_probe.py --self-test

The arm is a config patch (lots_base_buy / lots_base_sell x mult); the cards are the ordinary farm cards (per-side hourly curves inside).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CATALOG = os.path.join(ROOT, "run_catalog", "T508_WEIGHT_PROBE")
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"


def arm_config(base: dict, side: str, mult: float) -> dict:
    """The champion's config with one side's base lot multiplied (the only change)."""
    key = {"buy": "lots_base_buy", "sell": "lots_base_sell"}[side]
    cfg = dict(base)
    cfg[key] = round(float(base[key]) * float(mult), 6)
    return cfg


def weights_of(side: str, mult: float) -> tuple:
    """(wb, ws) of the multiplied side in the estimate's terms."""
    return (float(mult), 1.0) if side == "buy" else (1.0, float(mult))


def compare(ctrl_card: dict, arm_card: dict, side: str, mult: float) -> dict:
    """Estimate (from the control card's curves, weights of the arm) against the measured arm, money by money."""
    import t508_floor_levers as T
    from python_bridge.catalog import cardfile  # noqa: F401  (imported so a missing package fails here, not in the middle)
    wb, ws = weights_of(side, mult)
    doc_c = T._doc_of_card(ctrl_card)
    doc_a = T._doc_of_card(arm_card)
    a, b = T._ep(doc_c["window"][0]), T._ep(doc_c["window"][1])
    est = T.measure(T._cut(T._leg_w(doc_c, wb, ws), a, b))
    got = T.measure(T._cut(T._leg(doc_a), a, b))
    years = (b - a) / T._YEAR
    return {"weights": (wb, ws), "est": est, "got": got,
            "est_yearly": (est["income"] / years) / est["floor"] if est["floor"] else None,
            "got_yearly": (got["income"] / years) / got["floor"] if got["floor"] else None,
            "gap": {k: (100.0 * (est[k] - got[k]) / abs(got[k]) if got[k] else 0.0) for k in ("income", "floor")}}


def run(symbol: str, side: str, mult: float) -> int:
    import t215_realmoney as rm
    import farm_cache_warm as FW
    from python_bridge.catalog import cardfile
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")
    base = rm.champion_config(symbol, "robo")
    jobs = {"control": base, "%s_x%g" % (side, mult): arm_config(base, side, mult)}
    os.makedirs(CATALOG, exist_ok=True)
    cat = os.path.join(CATALOG, symbol)
    ok, lines = FW.warm(symbol, DATE_FROM, DATE_TO)
    for ln in lines:
        print("[прогрев] %s" % ln, flush=True)
    res, fail = dispatch_configs("t508_weight_probe", jobs, symbol, DATE_FROM, DATE_TO, rm.flags_for("control"), cat,
                                 mem_per_worker_mb=mem_per_worker_for(symbol, DATE_FROM, DATE_TO), local_per_worker_gb=3.0, local_cap=0,
                                 job_timeout=14400, allow_local_fallback=False, remote_max_workers=2)
    if fail:
        print("[t508] отказ: %s" % fail, flush=True)
        return 2
    ctrl = cardfile.read_json(cardfile.resolve(os.path.join(cat, "control.json")))
    arm = cardfile.read_json(cardfile.resolve(os.path.join(cat, "%s_x%g.json" % (side, mult))))
    r = compare(ctrl, arm, side, mult)
    print("[t508] %s %s x%g, веса (%g, %g): ОЦЕНКА доход %.0f пол %.0f год д/п %.3f | ИЗМЕРЕНО доход %.0f пол %.0f год д/п %.3f | расхождение доход %+.1f%% пол %+.1f%%"
          % (symbol, side, mult, r["weights"][0], r["weights"][1], r["est"]["income"], r["est"]["floor"], r["est_yearly"] or 0.0,
             r["got"]["income"], r["got"]["floor"], r["got_yearly"] or 0.0, r["gap"]["income"], r["gap"]["floor"]), flush=True)
    return 0


def self_test() -> int:
    base = {"lots_base_buy": 0.01, "lots_base_sell": 0.02, "x": 1}
    assert arm_config(base, "buy", 2)["lots_base_buy"] == 0.02 and arm_config(base, "sell", 2)["lots_base_sell"] == 0.04
    assert arm_config(base, "sell", 2)["lots_base_buy"] == 0.01 and base["lots_base_sell"] == 0.02     # the base is never mutated
    assert weights_of("buy", 2) == (2.0, 1.0) and weights_of("sell", 3) == (1.0, 3.0)
    print("t508_weight_probe self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbol", default="")
    ap.add_argument("--side", default="buy", choices=["buy", "sell"])
    ap.add_argument("--mult", type=float, default=2.0)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.symbol:
        ap.print_help()
        return 0
    return run(a.symbol.upper(), a.side, a.mult)


if __name__ == "__main__":
    sys.exit(main())
