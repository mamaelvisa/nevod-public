# -*- coding: utf-8 -*-
"""T-687: FALLING TAKE TIER AFTER KNEE N (the A8 white spot) - pilot on the sanctioned history
runner (t485_reserve.run_history: the champion with a config patch, signed tape, grace handled).

WHY. The operator asked 22.11: is a 'lower take expectation after knee N' worth trying. Take
decay by AGE is measured and negative (T-594: age365 4/17, take-decay 0/2); take decay by KNEE
NUMBER was never run - the white spot A8. The tier form is already piecewise
(engine/tiers.tp_pips: take_proffit_level1 + level1_corr x knee is a LINEAR slope), so the arm is
a pure CONFIG PATCH: level1_corr negative after knee N, level3 + fix_pips as the positive floor
(a negative tier take is the T-383 defect path - kept positive by construction).

ARMS. Control = the champion's STATIC twin (run_history static=True, no patch). Arms: N in
(4, 6, 8) x slope in (-0.25, -0.50) of the base take per knee. Window: early
2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, the Dukascopy tapes.

    python -X utf8 scripts/t687_falling_tier.py --mini     # GBPCAD mid: control + 2 arms
    python -X utf8 scripts/t687_falling_tier.py --self-test

JUDGED MINI: (1) the control's document exists with the arm name 'static'; (2) the arms' numbers
differ from the control's (the tier fired); (3) the -50% arm cuts more than the -25% arm
(monotonic in the slope - a number that can only look like this if the tier acts).
"""
# table:ok - a paired pilot table (control vs arms), no selection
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

ERAS = {"early": ("2010-05-20", "2014-12-01"),
        "mid": ("2015-01-20", "2022-05-01")}


def champion_take(sym: str) -> dict:
    """The champion's base take per side (the patch's slope is a share of it)."""
    import t485_reserve as RS
    from python_bridge.catalog import cardfile
    cat, rid = RS.champion_ref(sym)
    path = os.path.join(ROOT, "run_catalog", cat,
                        f"{sym}_NA_NA_NA_BS_{rid}.json")
    if not os.path.exists(path):
        path = os.path.join(ROOT, "run_catalog", cat,
                            f"{sym}_NA_NA_NA_BS_{rid}.json.gz")
    card = cardfile.read_json(path)
    cfg = card.get("config") or {}
    return {"buy": float(cfg.get("take_proffit_base_pips_buy", 33.0) or 33.0),
            "sell": float(cfg.get("take_proffit_base_pips_sell", 31.0) or 31.0)}


def tier_patch(take: dict, n: int, slope: float) -> dict:
    """The patch: the take falls slope x base_take per knee from knee N (the linear lvl1 tier),
    and from knee N+6 the level3 floor pins it at 30% of the base take. The MIDDLE band is
    allowed to cross zero on purpose (that IS the extreme of the mechanic - a deep basket
    closing at breakeven writes off its swap, the known T-594 note; the floor only keeps the
    DEEP band positive so the arm never runs the T-383 negative-target path forever).
    The SupervisorConfig field names carry the _base_ infix (take_proffit_level1_base_buy) - the
    worker's field_names filter drops any other spelling SILENTLY (measured 22.11: the first mini
    came back bit-identical because the patch keys did not exist)."""
    out = {}
    for side in ("buy", "sell"):
        t = take[side]
        out[f"take_proffit_level1_base_{side}"] = n
        # the EA's inputs are INTEGERS: the corr is rounded, the floor respects the
        # OnInit validation (fix_pips >= take_profit_control_noloss_fixpips = 3)
        out[f"take_proffit_level1_corr_base_{side}"] = int(round(slope * t))
        out[f"take_proffit_level2_base_{side}"] = 0
        out[f"take_proffit_level2_corr_base_{side}"] = 0
        out[f"take_proffit_level3_base_{side}"] = n + 6
        out[f"take_proffit_level3_fix_pips_base_{side}"] = max(3, int(round(0.3 * t)))
    return out


def run_history(sym: str, era: str, arm: str, patch: dict | None) -> str:
    import t485_reserve as RS
    d0, d1 = ERAS[era]
    return RS.run_history(sym, d0, d1, config_patch=patch, arm=arm, static=True)


def _drop_sidecars(sym: str, era: str) -> int:
    """Delete the rebuildable .npy sidecars of one era window (+ the conversion pair's). The
    verify path materializes them even with NEVOD_NO_SLICE_CACHE=1 (measured 23.11: 30.9 GB over
    10 windows filled D: and killed the run at cell 35 of 98); they rebuild from the parquet on
    demand, so the driver drops them per block and sweeps the leftovers on resume."""
    import glob as _g
    import t470_history as H
    d0, d1 = ERAS[era]
    tail = (dt.datetime.strptime(d1, "%Y-%m-%d") + dt.timedelta(days=21)).strftime("%Y-%m-%d")
    n = 0
    prefixes = {sym}
    try:
        prefixes.add(H.conv_pair(sym))
    except Exception:               # noqa: BLE001 - a fake symbol in a self-test has no spec
        pass
    for prefix in prefixes:
        if not prefix:
            continue
        for p in _g.glob(os.path.join(H.CACHE, f"{prefix}_{d0}_{tail}_*.npy")):
            try:
                os.remove(p)
                n += 1
            except OSError:                 # locked by a concurrent session: skip, it is
                continue                    # rebuildable and the next sweep will take it
    return n


def doc_summary(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        doc = json.load(fh)
    leg = doc.get("leg") or {}
    cycles = leg.get("cycles") or []
    income = sum(v for _t, v in cycles)
    hours = leg.get("hours") or []
    worst = min((r[1] for r in hours if r[1] is not None), default=0.0)
    # p95 lifetime from the raw cycles (the accept's hang yardstick)
    ages = [float(c["lifetime_hours"]) / 24.0 for c in (doc.get("cycles_raw") or [])
            if isinstance(c, dict) and c.get("lifetime_hours") is not None]
    ages.sort()
    p95 = ages[min(len(ages) - 1, int(0.95 * len(ages) + 0.5))] if ages else 0.0
    return {"cycles": len(cycles), "income": round(income, 1), "worst": round(worst, 1),
            "p95_days": round(p95, 1), "stop_out": doc.get("stop_out") is True,
            "ticks": doc.get("ticks")}


LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
N_VALUES = (4, 6, 8)
SLOPES = (-0.25, -0.50)


def _done(sym: str, era: str, arm: str) -> str | None:
    """A cell whose document already exists is EVIDENCE - the resume skips the run and returns
    the document path for the summary (the T-485 rule: saved documents are never replaced, a
    re-run is written beside)."""
    import t485_reserve as RS
    d0, d1 = ERAS[era]
    path = RS.hist_path(sym, d0, d1, arm)
    return path if os.path.exists(path) else None


def full() -> int:
    """The full pilot: 7 legs x 2 eras x (control + 6 arms), detached for the night."""
    rows = []
    for sym in LEGS:
        take = champion_take(sym)
        for era in ("early", "mid"):
            _drop_sidecars(sym, era)          # resume-time sweep of the crashed run's leftovers
            done = _done(sym, era, "static")
            if done:
                rows.append({"sym": sym, "era": era, "arm": "control", **doc_summary(done)})
                print(f"[full] {sym} {era} control: УЖЕ ЕСТЬ, пропускаю", flush=True)
            else:
                ctrl = run_history(sym, era, "", None)
                s = doc_summary(ctrl)
                rows.append({"sym": sym, "era": era, "arm": "control", **s})
                print(f"[full] {sym} {era} control: {s}", flush=True)
            for n in N_VALUES:
                for slope in SLOPES:
                    arm = f"tier{n}_{int(-slope * 100)}"
                    done = _done(sym, era, arm)
                    if done:
                        rows.append({"sym": sym, "era": era, "arm": arm, **doc_summary(done)})
                        print(f"[full] {sym} {era} {arm}: УЖЕ ЕСТЬ, пропускаю", flush=True)
                        continue
                    out = run_history(sym, era, arm, tier_patch(take, n, slope))
                    s = doc_summary(out)
                    rows.append({"sym": sym, "era": era, "arm": arm, **s})
                    print(f"[full] {sym} {era} {arm}: {s}", flush=True)
            freed = _drop_sidecars(sym, era)  # the block's own sidecars: rebuildable, drop them
            if freed:
                print(f"[full] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    import json as _json
    with open(os.path.join(ROOT, "docs", "reports", "T687_pilot_full.json"), "w",
              encoding="utf-8") as fh:
        _json.dump(rows, fh, indent=1, ensure_ascii=False)
    print(f"[full] готово: {len(rows)} ячеек")
    return 0


def mini() -> int:
    sym, era = "GBPCAD", "mid"
    take = champion_take(sym)
    print(f"[mini] {sym} {era}: контроль = статический двойник чемпиона, "
          f"тейк buy {take['buy']} / sell {take['sell']}")
    ctrl = run_history(sym, era, "", None)
    print(f"[mini] контроль: {doc_summary(ctrl)}")
    for slope in (-0.25, -0.50):
        patch = tier_patch(take, 6, slope)
        arm = f"tier6_{int(-slope * 100)}"
        out = run_history(sym, era, arm, patch)
        print(f"[mini] рука slope={slope}: {doc_summary(out)}")
    return 0


def self_test() -> int:
    take = {"buy": 33.0, "sell": 31.0}
    p = tier_patch(take, 6, -0.25)
    assert p["take_proffit_level1_base_buy"] == 6
    assert p["take_proffit_level1_corr_base_buy"] == int(round(-0.25 * 33.0))
    assert p["take_proffit_level3_base_buy"] == 12
    assert p["take_proffit_level3_fix_pips_base_buy"] == max(3, int(round(0.3 * 33.0)))
    assert p["take_proffit_level1_corr_base_sell"] == int(round(-0.25 * 31.0))
    assert isinstance(p["take_proffit_level1_corr_base_buy"], int)   # the EA input is int
    assert "grid_step_base_pips_buy" not in p               # nothing but the take tier moves
    # the sidecar guard matches the observed names (AUDCAD_2010-05-20_2014-12-22_<hash>.times.npy)
    d0, d1 = ERAS["early"]
    tail = (dt.datetime.strptime(d1, "%Y-%m-%d") + dt.timedelta(days=21)).strftime("%Y-%m-%d")
    assert tail == "2014-12-22", tail
    assert f"AUDCAD_{d0}_{tail}_" in "AUDCAD_2010-05-20_2014-12-22_fe41b32e608be868.parquet.times.npy"
    # the guard itself must RUN (it once died on a lost constant the self-test never touched)
    assert _drop_sidecars("ZZZXXX", "early") == 0
    print("самопроверка t687_falling_tier: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-687: falling take tier after knee N")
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
