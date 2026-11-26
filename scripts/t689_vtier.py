# -*- coding: utf-8 -*-
"""T-689: V-SHAPED TIERS - earn on the shallow knees, insure the deep ones. The take-V uses the
engine's piecewise tier (level1 up at knee 2, level2 falling from knee N: the deep slope is
corr1 + corr2); the LOT-V raises the shallow lot factor and caps the ladder depth so the deep
lots never exceed the twin's; the MUP arm is the naive global raise (the operator's question,
answered with the floor price). Run through the T-687 machinery (run_history, the twins).

    python -X utf8 scripts/t689_vtier.py --mini     # GBPCAD mid: twin + V1 + LV1 + MUP
    python -X utf8 scripts/t689_vtier.py --self-test
"""
# table:ok - a paired pilot table (control vs arms), no selection
from __future__ import annotations

import argparse
import sys

ROOT = None
import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_falling_tier as T7     # noqa: E402  (run_history, champion_take, tier_patch, ERAS)


def v_take_patch(take: dict, shallow_up: float, deep_n: int, deep_slope: float) -> dict:
    """The take V: level1 at knee 2 with a positive corr, level2 from knee N with a negative
    corr so the DEEP slope (corr1 + corr2) equals deep_slope x base_take; level3 floor at N+6."""
    out = {}
    for side in ("buy", "sell"):
        t = take[side]
        c1 = int(round(shallow_up * t))
        c2 = int(round(deep_slope * t - shallow_up * t))
        out[f"take_proffit_level1_base_{side}"] = 2
        out[f"take_proffit_level1_corr_base_{side}"] = c1
        out[f"take_proffit_level2_base_{side}"] = deep_n
        out[f"take_proffit_level2_corr_base_{side}"] = c2
        out[f"take_proffit_level3_base_{side}"] = deep_n + 6
        out[f"take_proffit_level3_fix_pips_base_{side}"] = max(3, int(round(0.3 * t)))
    return out


def _twin_lot_max(twin: dict, side: str) -> tuple[float, int]:
    from python_bridge.lot_tiers import LotTierSettings, cumulative_lot_multiplier
    g = lambda k, d: twin.get("%s_%s" % (k, side), d)
    base = float(g("lots_base", 0.01) or 0.01)
    st = LotTierSettings(multi_lots_level1=int(g("multi_lots_level1_base", 3) or 0),
                         multi_lots_factor=float(g("multi_lots_factor_base", 1.4) or 1.0),
                         multi_lots_level2=int(g("multi_lots_level2_base", 0) or 0),
                         multi_lots_level2_corr=float(g("multi_lots_level2_corr_base", 0.0) or 0.0),
                         multi_lots_level3=int(g("multi_lots_level3_base", 0) or 0),
                         multi_lots_level3_corr=float(g("multi_lots_level3_corr_base", 0.0) or 0.0),
                         mult4=int(g("mult4_base", 0) or 0), mult4_add=float(g("mult4_add_base", 0.0) or 0.0),
                         mult_stop=int(g("mult_stop_base", 14) or 0))
    ms = int(g("mult_stop_base", 14) or 14)
    n = int(g("max_open_orders_base", 15) or 15)
    lots = [base * cumulative_lot_multiplier(st, k) for k in range(1, n + 1)]
    if ms:
        lots = lots[:ms]
    return max(lots), ms


def v_lot_patch(twin: dict, shallow_up: float) -> dict:
    """The lot V: the shallow factor raised; the ladder capped at the knee where the RAISED
    cumulative lot first reaches the twin's own maximum (the deep lots never exceed the twin's)."""
    from python_bridge.lot_tiers import LotTierSettings, cumulative_lot_multiplier
    out = {}
    for side in ("buy", "sell"):
        g = lambda k, d: twin.get("%s_%s" % (k, side), d)
        base = float(g("lots_base", 0.01) or 0.01)
        f = float(g("multi_lots_factor_base", 1.4) or 1.0) * shallow_up
        n = int(g("max_open_orders_base", 15) or 15)
        twin_max, _ = _twin_lot_max(twin, side)
        st = LotTierSettings(multi_lots_level1=int(g("multi_lots_level1_base", 3) or 0),
                             multi_lots_factor=f,
                             multi_lots_level2=int(g("multi_lots_level2_base", 0) or 0),
                             multi_lots_level2_corr=float(g("multi_lots_level2_corr_base", 0.0) or 0.0),
                             multi_lots_level3=int(g("multi_lots_level3_base", 0) or 0),
                             multi_lots_level3_corr=float(g("multi_lots_level3_corr_base", 0.0) or 0.0),
                             mult4=int(g("mult4_base", 0) or 0), mult4_add=float(g("mult4_add_base", 0.0) or 0.0),
                             mult_stop=0)
        cap = None
        for k in range(1, n + 1):
            if base * cumulative_lot_multiplier(st, k) >= twin_max:
                cap = k
                break
        if cap is None:
            cap = n
        out[f"multi_lots_factor_base_{side}"] = round(f, 3)
        out[f"multi_lots_level1_base_{side}"] = int(g("multi_lots_level1_base", 3) or 0)
        out[f"mult_stop_base_{side}"] = cap
    return out


def mup_patch(twin: dict, up: float) -> dict:
    """The naive raise: the global factor up, NO trim (the operator's multiplier question)."""
    out = {}
    for side in ("buy", "sell"):
        f = float(twin.get(f"multi_lots_factor_base_{side}", 1.4) or 1.0) * up
        out[f"multi_lots_factor_base_{side}"] = round(f, 3)
    return out


def mini() -> int:
    sym, era = "GBPCAD", "mid"
    take = T7.champion_take(sym)
    import t613_s3_campaign as S3
    twin = S3.twin_config(sym)
    print(f"[mini] {sym} {era}: контроль = статический двойник, тейк {take}")
    ctrl = T7.run_history(sym, era, "", None)
    print(f"[mini] контроль: {T7.doc_summary(ctrl)}")
    arms = [("V1", v_take_patch(take, 0.25, 6, -0.25)),
            ("LV1", v_lot_patch(twin, 1.25)),
            ("MUP", mup_patch(twin, 1.25))]
    for name, patch in arms:
        out = T7.run_history(sym, era, name.lower(), patch)
        print(f"[mini] {name}: {T7.doc_summary(out)}")
    return 0


def self_test() -> int:
    take = {"buy": 33.0, "sell": 31.0}
    p = v_take_patch(take, 0.25, 6, -0.25)
    assert p["take_proffit_level1_base_buy"] == 2
    assert p["take_proffit_level1_corr_base_buy"] == int(round(0.25 * 33.0))
    assert p["take_proffit_level2_corr_base_buy"] == int(round(-0.25 * 33.0 - 0.25 * 33.0))
    assert p["take_proffit_level3_base_buy"] == 12
    twin = {"multi_lots_factor_base_buy": 1.4, "multi_lots_level1_base_buy": 3,
            "lots_base_buy": 0.01, "mult_stop_base_buy": 14, "max_open_orders_base_buy": 15,
            "multi_lots_factor_base_sell": 1.4, "multi_lots_level1_base_sell": 3,
            "lots_base_sell": 0.01, "mult_stop_base_sell": 14, "max_open_orders_base_sell": 15}
    lv = v_lot_patch(twin, 1.25)
    assert lv["multi_lots_factor_base_buy"] == round(1.4 * 1.25, 3)
    assert lv["mult_stop_base_buy"] < 14, lv          # the raised ladder must cap earlier
    mu = mup_patch(twin, 1.25)
    assert mu["multi_lots_factor_base_buy"] == round(1.4 * 1.25, 3)
    assert "mult_stop_base_buy" not in mu             # the naive raise trims nothing
    print("самопроверка t689_vtier: OK")
    return 0


def full() -> int:
    """The full pilot: 7 legs x 2 eras x (control + V1/V2/LV1/LV2/MUP1/MUP2), the T-687
    resume/sidecar pattern."""
    import t613_s3_campaign as S3
    rows = []
    for sym in T7.LEGS if hasattr(T7, "LEGS") else ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD",
                                                     "NZDCHF", "NZDUSD", "USDJPY"):
        take = T7.champion_take(sym)
        twin = S3.twin_config(sym)
        for era, (d0, d1) in T7.ERAS.items():
            if T7._done(sym, era, "static"):
                print(f"[full] {sym} {era} control: УЖЕ ЕСТЬ", flush=True)
            else:
                T7.run_history(sym, era, "", None)
                print(f"[full] {sym} {era} control: посчитан", flush=True)
            arms = [("v1", v_take_patch(take, 0.25, 6, -0.25)),
                    ("v2", v_take_patch(take, 0.5, 6, -0.5)),
                    ("lv1", v_lot_patch(twin, 1.25)),
                    ("lv2", v_lot_patch(twin, 1.5)),
                    ("mup1", mup_patch(twin, 1.25)),
                    ("mup2", mup_patch(twin, 1.5))]
            for name, patch in arms:
                if T7._done(sym, era, name):
                    print(f"[full] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                out = T7.run_history(sym, era, name, patch)
                print(f"[full] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[full] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-689 V-shaped tiers")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.mini:
        return mini()
    if args.full:
        return full()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
