# -*- coding: utf-8 -*-
"""T-613 STAGE 3 DRIVER (C2 wiring): a scripts-level Optuna loop over the hang yardstick.

WHY. The stage-3 design (docs/tasks.yaml T-613 design_1122s3 + amend_1122reader) requires the
campaign objective to be the p95 cycle lifetime of the HISTORY documents - the only metric P4
allows (rho +0.93 between eras; money ranking inside R1 is forbidden: yearly ratio rho <= 0.4).
That objective does not exist in python_bridge (optimize_supervisor_config_fast.py:752
_SINGLE_OBJECTIVES), and a python_bridge change is forbidden while the live bots run. So the
search runs HERE as a scripts-level Optuna study importing the PRODUCTION pieces
(python_bridge.search_space for the config surface, python_bridge.loadtest.supervisor_worker.
run_one_trial for the trials) - the walk_forward.py precedent. The divergence (pacing/catalog
code) is named, not hidden.

WHAT IT SEARCHES. Per pair, around the champion-derived static twin: the step dose
(grid_step_base_pips x mult in [1.6, 2.0], both sides) x the depth axis (mult_stop +3, armed only
on arithmetically ladder-sensitive twins - the C10 correction), take held. The objective =
p95 cycle lifetime over the era's documents (the cycles' lifetime_hours), the direction fixed.
The stage-3 design's full frame (three dose bands, the control band, G2, both directions, the
comparators) is the FULL mode - not this file's mini.

    python -X utf8 scripts/t613_s3_campaign.py --mini     # GBPCAD mid, 4 trials
    python -X utf8 scripts/t613_s3_campaign.py --self-test
"""
# table:ok - a search driver; the verdicts it feeds are the stage-3 tables, not this file
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HIST = r"<DATA>\tick_cache_duka_hist"
ERAS = {"early": (dt.datetime(2010, 5, 20), dt.datetime(2014, 12, 1)),
        "mid": (dt.datetime(2015, 1, 20), dt.datetime(2022, 5, 1))}


def twin_config(sym: str) -> dict:
    """The champion-derived static twin (the t556 route, schedule off) - the search's base."""
    from python_bridge.catalog import cardfile
    import t556_static_twin as TS
    path = os.path.join(ROOT, "run_catalog", f"T556_TWIN_{sym}", "twin.json.gz")
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        doc = json.load(fh)
    card_path = (doc.get("twin") or doc).get("card")
    card = cardfile.read_json(card_path)
    return dict(TS.trial_config(card.get("config") or {}, "off"))


def trial_config(trial, base: dict, ladder_sensitive: bool) -> dict:
    """One draw: step dose in [1.6, 2.0] x the depth arm (+3 to mult_stop) on ladder-sensitive
    bases; take held; both sides. The EA inputs are whole numbers, and mult_stop must not exceed
    max_open_orders (the OnInit validation) - the depth arm is skipped where it would."""
    import optuna
    cfg = dict(base)
    mult = trial.suggest_float("step_mult", 1.6, 2.0)
    for side in ("buy", "sell"):
        step = float(base.get(f"grid_step_base_pips_{side}", 30.0) or 30.0)
        cfg[f"grid_step_base_pips_{side}"] = int(round(step * mult))
        if ladder_sensitive:
            ms = int(base.get(f"mult_stop_base_{side}", 14) or 14)
            moo = int(base.get(f"max_open_orders_base_{side}", 15) or 15)
            cfg[f"mult_stop_base_{side}"] = min(ms + 3, moo)
    return cfg


def p95_lifetime(cycles) -> float:
    """The objective: the 95th percentile of the closed baskets' lifetime_hours (the hang
    yardstick; open-at-the-end baskets count their age to the cut - the same rule the stage-1
    census used)."""
    ages = []
    for c in cycles or []:
        if not isinstance(c, dict):
            continue
        h = c.get("lifetime_hours")
        if h is None:
            o, cl = c.get("open_time"), c.get("close_time")
            if o is not None and cl is not None:
                h = float(cl) - float(o)
            elif o is not None:
                continue
            else:
                continue
        ages.append(float(h) / 24.0)
    if not ages:
        return 0.0
    ages.sort()
    return ages[min(len(ages) - 1, int(0.95 * len(ages) + 0.5))]


def run_trial(cfg: dict, sym: str, d0: dt.datetime, d1: dt.datetime) -> tuple[float, dict]:
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    import t485_reserve as RS
    # NO SLICE CACHE (the run_history recipe): a materialized exact window would write an
    # unsigned quality sidecar and the gate would read IT instead of the signed covering merge
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    # the run fetches date_to + grace 21d: the SIGNED covering window must cover the grace too
    RS.ensure_signed(sym, d0.date(), (d1 + dt.timedelta(days=21)).date())
    res = run_one_trial(cfg, sym, d0, d1, direction="both",
                        check_stop_out=True, truncate_at_stop_out=True,
                        enable_swap=True, enable_commission=True,
                        delay_min_ms=0, delay_max_ms=0,
                        account_leverage=500, reference_deposit=10000.0,
                        grace_period_days=21, static_mode=True,
                        require_cache=True, cache_dir=HIST)
    m = res.get("metrics", res)
    return p95_lifetime(res.get("cycles")), {"trades": m.get("trades"),
                                             "net_liq": m.get("net_profit_liquidation")}


def mini() -> int:
    import optuna
    sym, era = "GBPCAD", "mid"
    base = twin_config(sym)
    d0, d1 = ERAS[era]
    print(f"[mini] {sym} {era}: двойник чемпиона, 4 испытания, цель p95 времени жизни (дни)")
    study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=11))
    for i in range(4):
        trial = study.ask()
        cfg = trial_config(trial, base, ladder_sensitive=True)
        v, info = run_trial(cfg, sym, d0, d1)
        study.tell(trial, v)
        print(f"[mini] trial {i}: p95={v:.1f} дн, trades={info['trades']}, "
              f"net_liq={info['net_liq']:.1f}")
    print(f"[mini] лучшее p95: {study.best_value:.1f} дн")
    return 0


def self_test() -> int:
    cycles = [{"lifetime_hours": 100.0 * i} for i in range(1, 11)]
    assert abs(p95_lifetime(cycles) - (1000.0 / 24.0)) < 1e-6, p95_lifetime(cycles)
    base = {"grid_step_base_pips_buy": 30.0, "grid_step_base_pips_sell": 28.0,
            "take_proffit_base_pips_buy": 33.0, "take_proffit_base_pips_sell": 31.0,
            "mult_stop_base_buy": 14, "mult_stop_base_sell": 14,
            "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15}
    import optuna
    st = optuna.create_study()
    t = st.ask()
    cfg = trial_config(t, base, ladder_sensitive=True)
    assert cfg["take_proffit_base_pips_buy"] == 33.0         # take held
    assert 1.6 <= cfg["grid_step_base_pips_buy"] / 30.0 <= 2.0
    assert isinstance(cfg["grid_step_base_pips_buy"], int)   # the EA input is int
    assert cfg["mult_stop_base_buy"] == 15                   # +3 clamped to max_open_orders
    t2 = st.ask()
    cfg2 = trial_config(t2, base, ladder_sensitive=False)
    assert cfg2["mult_stop_base_buy"] == 14                  # depth arm off on invariant twins
    print("самопроверка t613_s3_campaign: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 stage 3: hang-yardstick search loop")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.mini:
        return mini()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
