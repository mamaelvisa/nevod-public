# -*- coding: utf-8 -*-
"""Re-run one YEAR_VERIFY job locally with engine tracing armed, then print
its gap against the stored MT5 pass.

The stored MT5 results and agent logs make an engine fix cheap to judge: no
tester pass is needed, only a python re-run. This script is the driver for
the log-diff loop - it produces the traces that scripts/candle_filter_diff.py
and scripts/cooldown_diff.py pair against the pass's own log lines
(scripts/ladder_trace_diff.py and scripts/basket_diff.py are the ladder and
basket arms of the same idea).

Usage:
    python scripts/trace_run.py AUDNZD_s4 --trace cooldown
    python scripts/trace_run.py GBPAUD_s3 --trace candle,cooldown
    python scripts/trace_run.py GBPAUD_s3 AUDNZD_s4 --trace none   # gap only
"""
import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from year_verify_campaign import WORKER_FLAGS, _job_payload, _py_liquidation, _post_liquidation_cycles  # noqa: E402

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
# each trace kind gets its own scratch dir so the diff tools can default to a
# predictable path: scratch/<kind>/<key>.trace.txt
TRACES = {"candle": "NEVOD_CANDLE_TRACE",
          "cooldown": "NEVOD_COOLDOWN_TRACE",
          "ladder": "NEVOD_LADDER_TRACE",
          "basket": "NEVOD_BASKET_TRACE",
          "addgate": "NEVOD_ADDGATE_TRACE"}
# addgate fires per TICK, so the engine refuses to run it without a window
WINDOWED = {"addgate": "NEVOD_ADDGATE_WINDOW"}


def run(key: str, man: dict, st: dict, kinds: list, window: str | None = None) -> dict:
    job = next(j for j in man["jobs"] if j["key"] == key)
    home = os.path.join(ROOT, "scratch", kinds[0] if kinds else "candle")
    os.makedirs(home, exist_ok=True)
    cfg_path = os.path.join(home, f"{key}.json")
    json.dump(_job_payload(man, job), open(cfg_path, "w"))

    env = dict(os.environ)
    for name, var in TRACES.items():
        env.pop(var, None)
        env.pop(WINDOWED.get(name, "_"), None)
        if name in kinds:
            if name in WINDOWED:
                if not window:
                    sys.exit(f"--trace {name} needs --window '<iso_from>,<iso_to>'")
                env[WINDOWED[name]] = window
            d = os.path.join(ROOT, "scratch", name)
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, f"{key}.trace.txt")
            if os.path.exists(path):
                os.remove(path)  # the engine APPENDS - a stale file merges two runs
            env[var] = path

    t0 = time.time()
    res = subprocess.run(
        [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
         cfg_path, job["symbol"], man["date_from"], man["date_to"], *WORKER_FLAGS],
        capture_output=True, text=True, cwd=ROOT, env=env, timeout=14400)
    dur = time.time() - t0
    if res.returncode != 0:
        return {"key": key, "error": res.stderr[-400:], "seconds": dur}

    payload = json.loads(res.stdout.strip().splitlines()[-1])
    open(os.path.join(home, f"{key}.run.log"), "w", encoding="utf-8").write(res.stdout)
    mt5 = st["mt5_results"][key]["result"]["profit"]
    py = _py_liquidation(payload)
    return {"key": key, "mt5": mt5, "py": py, "gap_pct": (mt5 - py) / abs(mt5) * 100,
            "trades": (payload.get("metrics") or {}).get("trades"),
            "ghost_cycles": _post_liquidation_cycles(payload), "seconds": dur}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("keys", nargs="+")
    ap.add_argument("--trace", default="candle",
                    help="comma-separated: " + ",".join(TRACES) + " (or none)")
    ap.add_argument("--window", default=None,
                    help="'<iso_from>,<iso_to>' - required by per-tick traces "
                         "(" + ",".join(WINDOWED) + ")")
    args = ap.parse_args()

    kinds = [k for k in args.trace.split(",") if k and k != "none"]
    bad = [k for k in kinds if k not in TRACES]
    if bad:
        sys.exit(f"unknown trace kind(s): {bad}; known: {list(TRACES)}")

    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    st = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))

    # T-092: колонка - ПИТОНОВСКИЕ корзины (payload metrics), а не сделки
    # тестера; у MT5 одноимённая метрика считает позиции и здесь не выводится
    print(f"{'key':<14}{'MT5':>11}{'python':>11}{'gap%':>9}{'py-корз':>8}{'sec':>7}")
    for key in args.keys:
        r = run(key, man, st, kinds, args.window)
        if "error" in r:
            print(f"{key:<14} FAILED after {r['seconds']:.0f}s: {r['error']}")
            continue
        print(f"{r['key']:<14}{r['mt5']:>11.2f}{r['py']:>11.2f}{r['gap_pct']:>9.2f}"
              f"{r['trades'] or 0:>8}{r['seconds']:>7.0f}"
              + ("   stopped-out" if r["ghost_cycles"] else ""))


if __name__ == "__main__":
    main()
