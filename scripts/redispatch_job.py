# -*- coding: utf-8 -*-
"""Re-run ONE YEAR_VERIFY job's MT5 pass on today's data, without touching the
stored ground truth.

Why this exists (core #108 UPDATE 15): AUDNZD_s4's whole year hangs on the EA
opening a BUY at 2024-07-01 17:18:00, and a fresh probe proved the Tester's
ticks and M1 bars for that day are IDENTICAL to our cache today, while the
merged candle size those bars produce (39 points) is one short of the
threshold the EA cleared. Same inputs and same arithmetic cannot give two
answers - so the stored pass must have run on a different tick vintage. This
re-dispatches the identical job and lets the two passes be compared.

The agent log is snapshotted as <key>.recheck.log - NEVER over <key>.log,
which every diff tool in scripts/ treats as ground truth.

Usage:
    python scripts/redispatch_job.py AUDNZD_s4
"""
import argparse
import glob as _glob
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from year_verify_campaign import OUT, AGENTLOG_DIR, _window  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("--timeout", type=int, default=5400)
    args = ap.parse_args()

    from python_bridge.optimize_supervisor_config import run_backtest_pass
    from python_bridge.set_converter import full_surface_for_tester

    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    st = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))
    job = next(j for j in man["jobs"] if j["key"] == args.key)
    d_from, d_to, fetch_to = _window(man)

    # identical full-surface emission to phase_mt5 via the ONE sanctioned
    # builder (2026-07-26 R314-comment-leak fix - see full_surface_for_tester)
    full = full_surface_for_tester(job["set_path"])
    full["FinalGridDate"] = d_to.strftime("%Y.%m.%d")
    full["SupervisorReplayEnabled"] = "false"

    stored = st["mt5_results"].get(args.key, {}).get("result", {})
    print(f"re-dispatch {args.key} ({job['symbol']}, {job['set_name'][:60]})")
    print(f"  stored pass: profit={stored.get('profit')} trades={stored.get('trades')}")
    t0 = time.time()
    result = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol=job["symbol"],
        timeframe="H1", date_from=d_from, date_to=fetch_to,
        replay_file_name="unused.jsonl", deposit=10000.0, currency="USD",
        leverage=500, model=4, timeout_sec=args.timeout,
        raw_tester_inputs="\n".join(f"{k}={v}" for k, v in full.items()))
    dur = time.time() - t0

    dst = os.path.join(AGENTLOG_DIR, f"{args.key}.recheck.log")
    for al in _glob.glob(r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"):
        shutil.copy2(al, dst)
    print(f"  fresh pass : profit={result.get('profit')} trades={result.get('trades')} ({dur:.0f}s)")
    print(f"  agent log  : {dst}")
    if stored.get("profit") is not None and result.get("profit") is not None:
        d = result["profit"] - stored["profit"]
        print(f"  delta      : {d:+.2f}"
              + ("   IDENTICAL - the tick vintage is not the explanation"
                 if abs(d) < 0.005 else
                 "   DIFFERENT - the stored pass ran on other data"))


if __name__ == "__main__":
    main()
