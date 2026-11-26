# -*- coding: utf-8 -*-
"""Stress-star (Д3а) around the BENCH_XAU_GRID profit island.

The bench's gs×ml matrix already IS a 2D robustness slice; this star adds
the OTHER EngineSettings axes the bench held fixed (TP, lot multiplier,
MultStop, ladder AddPips) around the island centers, same recipe as the
bench (fast interleaved + piggy, SO50, costs on, $10k, 1:500,
2022-01-01..2025-01-01). Metric = piggy_total; robust block = worst
neighbor piggy vs center + earliest death shift.

Cards: run_catalog/STRESS_STAR_XAU/<center>__<tag>.json (one per RUN,
resumable) + per-center summary <center>.star.json after all its runs.

Local-only (the XAU tape + derived npy are mmap-shared per machine; the
FARMNODE shard isn't worth a custom remote runner for ~70 runs).

Usage:
    python scripts/stress_star_xau.py [--workers 0] [--report]
"""
import argparse
import dataclasses
import json
import os
import random
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SYMBOL = "XAUUSD"
DATE_FROM = datetime(2022, 1, 1)
DATE_TO = datetime(2025, 1, 1)
FETCH_TO = datetime(2025, 4, 1)
DEPOSIT = 10000.0
OUT_DIR = os.path.join(ROOT, "run_catalog", "STRESS_STAR_XAU")
BENCH_DIR = os.path.join(ROOT, "run_catalog", "BENCH_XAU_GRID")

# island centers from the finished bench (see BENCH_XAU_GRID/_REPORT.md)
CENTERS: list[tuple[int, float]] = [(105, 18.8), (105, 15.8), (110, 16.8), (115, 19.3)]

# EngineSettings axis -> (step, low clip, is_int); applied to BOTH sides.
# xau.set base: take_proffit=14, multi_lots_factor=1.4, mult_stop=15,
# grid_value=1 (GridStep_AddPips analogue).
AXES: dict[str, tuple[float, float, bool]] = {
    "grid_step":         (5,   5,    True),   # bench granularity
    "max_lot":           (0.5, 0.1,  False),
    "take_proffit":      (3,   2,    True),
    "multi_lots_factor": (0.1, 1.0,  False),
    "mult_stop":         (3,   1,    True),
    "grid_value":        (1,   0,    True),   # ladder AddPips
}
CUBE_POINTS = 4
CUBE_AXES = ["grid_step", "max_lot", "take_proffit", "multi_lots_factor"]


def center_tag(gs: float, ml: float) -> str:
    return f"gs{gs:g}_ml{ml:g}"


def build_jobs() -> list[dict]:
    """One dict per run: {center:(gs,ml), tag, overrides{field:value}}."""
    jobs = []
    for gs, ml in CENTERS:
        base = {"grid_step": gs, "max_lot": ml, "take_proffit": 14,
                "multi_lots_factor": 1.4, "mult_stop": 15, "grid_value": 1}
        jobs.append({"center": (gs, ml), "tag": "center", "overrides": dict(base)})
        for axis, (step, lo, is_int) in AXES.items():
            for sign in (+1, -1):
                val = base[axis] + sign * step
                val = max(lo, round(val) if is_int else val)
                if val == base[axis]:
                    continue
                o = dict(base)
                o[axis] = int(val) if is_int else round(float(val), 4)
                jobs.append({"center": (gs, ml),
                             "tag": f"{axis}{'+' if sign > 0 else '-'}", "overrides": o})
        for k in range(CUBE_POINTS):
            rng = random.Random(f"xau-{gs}-{ml}-cube-{k}")
            o = dict(base)
            for axis in CUBE_AXES:
                step, lo, is_int = AXES[axis]
                val = o[axis] + rng.uniform(-step / 2, step / 2)
                val = max(lo, val)
                o[axis] = int(round(val)) if is_int else round(float(val), 4)
            jobs.append({"center": (gs, ml), "tag": f"cube{k}", "overrides": o})
    return jobs


def _run_card_path(job: dict) -> str:
    gs, ml = job["center"]
    return os.path.join(OUT_DIR, f"{center_tag(gs, ml)}__{job['tag']}.json")


# --- worker side (mirrors bench_xau_grid.py: mmap tape + derived npy) ----
_CTX: dict = {}


def _set_path() -> str:
    for cand in (os.path.join(ROOT, "sets", "Сеты с рабочего стола", "Xauusd", "xau.set"),
                 os.path.join(ROOT, "xau.set")):
        if os.path.exists(cand):
            return cand
    raise FileNotFoundError("xau.set not found")


def _derived_paths() -> dict:
    return {"spread_points": os.path.join(BENCH_DIR, "_derived_spread_points.npy"),
            "bar_range_pips": os.path.join(BENCH_DIR, "_derived_bar_range.npy"),
            "minutes_i64": os.path.join(BENCH_DIR, "_derived_minutes.npy")}


def _init_worker():
    import numpy as np
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.set_converter import convert_file

    _CTX["conv"] = convert_file(_set_path(), strict=True)
    _CTX["spec"] = symbol_spec.load(SYMBOL)
    _CTX["pip_size"] = tick_cache.load_pip_size(SYMBOL)
    _CTX["ticks"] = tick_cache.load_or_fetch_mmap(SYMBOL, DATE_FROM, FETCH_TO, require_cache=True)
    _CTX["final"] = np.datetime64(DATE_TO.isoformat())
    _CTX["derived"] = {name: np.load(path, mmap_mode="r")
                       for name, path in _derived_paths().items() if os.path.exists(path)}


def _run_job(job: dict):
    from python_bridge import provenance
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

    conv, spec, pip_size = _CTX["conv"], _CTX["spec"], _CTX["pip_size"]
    ticks, final = _CTX["ticks"], _CTX["final"]
    gates = GateTimers()

    def make(is_buy):
        base = conv.long_settings if is_buy else conv.short_settings
        settings = dataclasses.replace(base, final_stop_trading=final, **job["overrides"])
        extra = {} if SYMBOL == "EURUSD" else {"point_size": spec.point}
        eng = VectorizedTickGridEngine(
            settings, pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot,
            is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, collect_float_curve=False, **extra,
        )
        eng._precomputed_derived = _CTX["derived"]
        return eng

    t0 = time.time()
    short_eng, long_eng = make(False), make(True)
    short_cycles, long_cycles = run_interleaved_fast(
        short_eng, long_eng, ticks, account_guards=conv.guards, deposit=DEPOSIT,
        stop_out_level_percent=50.0, ledger_sweep=True,
    )
    all_cycles = short_cycles + long_cycles
    closed = [c for c in all_cycles if c.closed]
    open_snap = [c for c in all_cycles if not c.closed]
    gs, ml = job["center"]
    card = {
        "star": "STRESS_STAR_XAU", "center": center_tag(gs, ml), "tag": job["tag"],
        "overrides": job["overrides"], "symbol": SYMBOL,
        "window": [DATE_FROM.isoformat(), DATE_TO.isoformat()],
        "recipe": {"mode": "fast_interleaved+piggy", "stop_out": 50.0, "swap": True,
                   "commission": True, "delay_ms": [0, 0], "deposit": DEPOSIT, "leverage": 500},
        "closed_cycles": len(closed),
        "withdrawn": round(short_eng.ledger_withdrawn, 2),
        "active_balance": round(short_eng.ledger_active_balance, 2),
        "piggy_total": round(short_eng.ledger_withdrawn + short_eng.ledger_active_balance
                             + sum(c.profit for c in open_snap) - DEPOSIT, 2),
        "stopped_out_at": str(short_eng.stopped_out_at) if short_eng.stopped_out_at is not None else None,
        "elapsed_sec": round(time.time() - t0, 1),
        "provenance": provenance.engine_fingerprint(engine="fast_interleaved"),
    }
    card = provenance.seal(card)
    path = _run_card_path(job)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return job, card["piggy_total"], card["stopped_out_at"], card["elapsed_sec"]


def summarize() -> None:
    from python_bridge import provenance
    for gs, ml in CENTERS:
        ctag = center_tag(gs, ml)
        runs = {}
        for fn in os.listdir(OUT_DIR):
            if fn.startswith(ctag + "__") and fn.endswith(".json"):
                c = json.load(open(os.path.join(OUT_DIR, fn), encoding="utf-8"))
                runs[c["tag"]] = c
        if "center" not in runs:
            print(f"[star-xau] {ctag}: center missing, skip summary")
            continue
        ce = runs["center"]
        neigh = {t: c for t, c in runs.items() if t != "center"}
        if not neigh:
            continue
        floor_tag = min(neigh, key=lambda t: neigh[t]["piggy_total"])
        deaths = {t: c["stopped_out_at"] for t, c in neigh.items() if c["stopped_out_at"]}
        summary = {
            "star": "STRESS_STAR_XAU", "center": ctag,
            "center_piggy": ce["piggy_total"], "center_death": ce["stopped_out_at"],
            "neighbors": {t: {"piggy_total": c["piggy_total"], "death": c["stopped_out_at"],
                              "overrides": c["overrides"]} for t, c in neigh.items()},
            "robust": {
                "piggy_floor": neigh[floor_tag]["piggy_total"],
                "piggy_floor_axis": floor_tag,
                "piggy_floor_delta": round(neigh[floor_tag]["piggy_total"] - ce["piggy_total"], 2),
                "neighbors_positive": sum(1 for c in neigh.values() if c["piggy_total"] > 0),
                "neighbors_total": len(neigh),
                "earliest_death": min(deaths.values()) if deaths else None,
            },
            "generated_at": datetime.utcnow().isoformat() + "Z",
        }
        summary = provenance.seal(summary)
        path = os.path.join(OUT_DIR, f"{ctag}.star.json")
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        r = summary["robust"]
        print(f"[star-xau] {ctag}: piggy {ce['piggy_total']:+.0f} -> floor "
              f"{r['piggy_floor']:+.0f} ({r['piggy_floor_axis']}), "
              f"{r['neighbors_positive']}/{r['neighbors_total']} соседей в плюсе")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report:
        summarize()
        return

    os.makedirs(OUT_DIR, exist_ok=True)
    jobs = [j for j in build_jobs() if not os.path.exists(_run_card_path(j))]
    print(f"[star-xau] {len(jobs)} runs pending", flush=True)
    if jobs:
        workers = args.workers
        if workers <= 0:
            import multiprocessing
            import psutil
            budget = psutil.virtual_memory().available * 0.85
            workers = int(max(1, min(multiprocessing.cpu_count() - 2, 14,
                                     budget // int(1.2 * 2**30))))
        print(f"[star-xau] pool {workers} workers", flush=True)
        import multiprocessing as mp
        done = 0
        with mp.get_context("spawn").Pool(workers, initializer=_init_worker) as pool:
            for job, piggy, so, sec in pool.imap_unordered(_run_job, jobs):
                done += 1
                gs, ml = job["center"]
                print(f"[star-xau] {center_tag(gs, ml)}/{job['tag']}: piggy={piggy:+.0f}"
                      f"{' SO@' + so if so else ''} ({sec:.0f}s) [{done}/{len(jobs)}]", flush=True)
    summarize()


if __name__ == "__main__":
    main()
