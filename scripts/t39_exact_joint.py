# -*- coding: utf-8 -*-
"""T39 final step: the EXACT one-account run of the basket's worst quarter.

Everything so far is a summed lower bound: each leg met its drawdown on its
own account, so shared-margin coupling (one leg's trouble shrinking free
margin for all) is absent from the number. This runs the real thing -
build_legs_from_configs + engine run_portfolio on ONE account - for the
binding window found by the sweep (2024-06..09, joint floating -4641 by
summation) and reports how much deeper the true joint path goes.

Deposit is the basket total (4 legs x $10k reference = $40k): lot sizes
come from the configs, so floating P&L in $ is deposit-independent; the
deposit only decides stop-out proximity, and the honest comparison is one
account carrying what the four separate accounts carried together.

    python -X utf8 scripts/t39_exact_joint.py [--window 2024-06-01 2024-09-01]
        [--deposit 40000]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

LEGS = {  # run -> символ; чемпион берётся из wf_state по окну
    "T3_EURCAD": "EURCAD", "T3_USDCAD": "USDCAD",
    "T3_GBPUSD": "GBPUSD", "T13R_GBPJPY": "GBPJPY",
}


def champion_cfg(run: str, win_start: str) -> dict:
    st = json.load(open(os.path.join(ROOT, "run_catalog", run, "wf_state.json"),
                        encoding="utf-8"))
    for k, v in st["folds"].items():
        if (v.get("oos") or [""])[0][:10] != win_start:
            continue
        top = (v.get("is_top") or [{}])[0]["run_id"]
        hits = glob.glob(os.path.join(ROOT, "run_catalog", run, f"{k}_IS",
                                      f"*{top[:8]}*.json"))
        card = json.load(open(hits[0], encoding="utf-8"))
        return card["config"]
    raise SystemExit(f"{run}: нет фолда с OOS от {win_start}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", nargs=2, default=["2024-06-01", "2024-09-01"])
    ap.add_argument("--deposit", type=float, default=40000.0)
    a = ap.parse_args()
    date_from = datetime.fromisoformat(a.window[0])
    date_to = datetime.fromisoformat(a.window[1])

    from python_bridge.config import SupervisorConfig
    from python_bridge.basket_builder import build_legs_from_configs
    from python_bridge.engine.portfolio import run_portfolio
    from python_bridge.basket_seismo import joint_hourly_curves

    configs = {}
    for run, sym in LEGS.items():
        cfg = champion_cfg(run, a.window[0])
        # the card's config dict is the SupervisorConfig field set MINUS
        # symbol, which the catalog stores at card level
        configs[sym] = SupervisorConfig(symbol=sym, **cfg)
        print(f"[t39x] {sym}: чемпион {run} загружен", flush=True)

    # T-006. Этот драйвер - главный экспонат задачи: 14.08 он жёг ядро 57
    # часов, напечатав пять строк при старте. Считать «окно N из M» здесь
    # нечего - работа монолитная, четыре ноги и ОДИН run_portfolio, - поэтому
    # вопрос другой: работает он или встал. Отвечает прирост CPU между
    # ударами, см. python_bridge/progress.py.
    from python_bridge.progress import Heartbeat

    with Heartbeat(f"t39x сборка ног {a.window[0]}..{a.window[1]}"):
        legs = build_legs_from_configs(configs, date_from, date_to,
                                       collect_float_curve=True)
    print(f"[t39x] {len(legs)} ног собрано, гоню один счёт "
          f"{a.window[0]}..{a.window[1]} @ ${a.deposit:.0f}", flush=True)
    with Heartbeat(f"t39x один счёт на {len(legs)} ног @ ${a.deposit:.0f}"):
        results = run_portfolio(legs, deposit=a.deposit,
                                stop_out_level_percent=50.0)

    jc = joint_hourly_curves(legs)
    fmin = np.asarray(jc.get("joint_floating_min") if isinstance(jc, dict) else None)
    if fmin is None or fmin.size == 0:
        # fall back to whatever hourly floating series the dict carries
        for k, v in (jc.items() if isinstance(jc, dict) else []):
            if "float" in k and isinstance(v, (list, np.ndarray)) and len(v):
                fmin = np.asarray(v); print(f"[t39x] беру ряд {k}", flush=True)
                break
    so = [getattr(l.short_engine, "stopped_out_at", None) for l in legs]
    n_cycles = sum(len(sc) + len(lc) for sc, lc in results)
    out = {
        "window": a.window, "deposit": a.deposit,
        "joint_floating_min": float(fmin.min()) if fmin is not None and fmin.size else None,
        "stop_outs": [str(s) for s in so if s],
        "cycles": n_cycles,
        "lower_bound_by_summation": -4641.0,
        "curve_keys": sorted(jc.keys()) if isinstance(jc, dict) else str(type(jc)),
    }
    print(json.dumps(out, ensure_ascii=False, indent=1), flush=True)
    dst = os.path.join(ROOT, "run_catalog", "T39_JOINT", "exact_2024-06.json")
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"-> {dst}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
