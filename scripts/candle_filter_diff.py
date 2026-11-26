# -*- coding: utf-8 -*-
"""Diff python's first-order candle-filter decisions against the EA's own.

The residual after core #108's engine fixes concentrates on the first-order
gate (CORE_LOG UPDATE 10/11): two independent jobs' entire year-long gap is a
single first-order decision on an extreme-volatility day. The EA logs every
candle-SIZE rejection it makes -

    Размер свечей 426 больше допустимого значения 260.
    Размер свечей 3 меньше допустимого значения 70.

- with the threshold already multiplied by bit_multiplier (MaxPips 26 -> 260),
so a stored agent log is ground truth for the filter, exactly as it was for
the gap ladder. python's side comes from NEVOD_CANDLE_TRACE.

Both streams are in POINTS: the EA logs to_pips()' own integer output, and
the engine traces the same integer it compares (core #108 - the gate used to
convert back to pips, which is what made it reject an exact 260-point candle
the EA passed). A run traced before that fix reports its sizes in pips, so a
uniform 10x on every paired row means a stale trace, not a divergence.

Note what the EA does NOT log: successful evaluations, direction-signal
failures, and the sleeps themselves. So this compares the SIZE-rejection
streams; a python size-rejection with no MT5 counterpart (or vice versa) at
the same bar is the finding.

Usage:
    python scripts/candle_filter_diff.py GBPAUD_s3
    python scripts/candle_filter_diff.py GBPAUD_s3 --from 2025.04.02 --to 2025.04.06
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from ladder_trace_diff import select_pass  # noqa: E402

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
AGENTLOGS = os.path.join(OUT, "agentlogs")

RE_TIME = re.compile(r"(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
RE_SIZE = re.compile(r"Размер свечей (\d+) (меньше|больше) допустимого значения (\d+)")
RE_PY = re.compile(r"^(\S+) (BUY |SELL) bars=(\d+) allowed=(\d) reason=(\S+) "
                   r"size=(\S+) skip=(\S+) sleep_until=(\S+)")
SIDE_RU = {"Покупка": "BUY", "Продажа": "SELL"}


def mt5_rejections(key, symbol, mt5_profit):
    lo, hi, _ = select_pass(os.path.join(AGENTLOGS, f"{key}.log"), symbol, mt5_profit)
    lines = open(os.path.join(AGENTLOGS, f"{key}.log"), "r",
                 encoding="utf-16-le", errors="replace").readlines()[lo:hi]
    out = []
    for raw in lines:
        m = RE_SIZE.search(raw)
        t = RE_TIME.search(raw)
        if not (m and t):
            continue
        side = "SELL" if "[Продажа]" in raw else ("BUY" if "[Покупка]" in raw else "?")
        out.append({"time": t.group(1), "side": side, "size": int(m.group(1)),
                    "kind": "max" if m.group(2) == "больше" else "min",
                    "threshold": int(m.group(3))})
    return out


def py_trace(path):
    out = []
    for raw in open(path, encoding="utf-8"):
        m = RE_PY.match(raw.rstrip("\n"))
        if not m:
            continue
        date, _, clock = m.group(1).partition("T")
        out.append({"time": f"{date.replace('-', '.')} {clock.split('.')[0]}",
                    "side": m.group(2).strip(), "bars": int(m.group(3)),
                    "allowed": m.group(4) == "1", "reason": m.group(5),
                    "size": m.group(6), "skip": m.group(7), "sleep_until": m.group(8)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("--trace", default=None)
    ap.add_argument("--from", dest="t_from", default=None)
    ap.add_argument("--to", dest="t_to", default=None)
    ap.add_argument("--max-rows", type=int, default=40)
    args = ap.parse_args()

    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    job = next(j for j in man["jobs"] if j["key"] == args.key)
    st = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))
    prof = st["mt5_results"].get(args.key, {}).get("result", {}).get("profit")
    cfg = job["cfg"]

    mt5 = mt5_rejections(args.key, job["symbol"], prof)
    trace = args.trace or os.path.join(ROOT, "scratch", "candle", f"{args.key}.trace.txt")
    py = py_trace(trace)
    if args.t_from:
        mt5 = [r for r in mt5 if r["time"] >= args.t_from]
        py = [r for r in py if r["time"] >= args.t_from]
    if args.t_to:
        mt5 = [r for r in mt5 if r["time"] <= args.t_to]
        py = [r for r in py if r["time"] <= args.t_to]

    py_rej = [r for r in py if r["reason"] in ("min_pips", "max_pips")]
    print(f"{args.key}  filter: {cfg['candles_for_open_first_order']} bars of "
          f"{cfg['candle_filter_tf_minutes']}m, "
          f"{cfg['candles_for_open_first_order_min_pips']}..{cfg['candles_for_open_first_order_max_pips']} pips")
    print(f"  MT5 size-rejections : {len(mt5):>6}   {Counter(r['kind'] for r in mt5)}")
    print(f"  python evaluations  : {len(py):>6}   {Counter(r['reason'] for r in py)}")
    print(f"  python size-rejects : {len(py_rej):>6}   "
          f"{Counter(r['reason'] for r in py_rej)}")

    # pair on (time, side): the EA evaluates on closed bars, so both streams
    # carry the same bar-boundary timestamps when they agree
    mkey = {(r["time"], r["side"]) for r in mt5}
    pkey = {(r["time"], r["side"]) for r in py_rej}
    both, only_mt5, only_py = mkey & pkey, mkey - pkey, pkey - mkey
    print(f"\n  same (time,side) rejection in both : {len(both)}")
    print(f"  MT5 rejected, python did NOT       : {len(only_mt5)}")
    print(f"  python rejected, MT5 did NOT       : {len(only_py)}")

    byk = {(r["time"], r["side"]): r for r in mt5}
    bypk = {(r["time"], r["side"]): r for r in py_rej}
    mism = [(k, byk[k], bypk[k]) for k in sorted(both)
            if abs(byk[k]["size"] - float(bypk[k]["size"])) > 0.5]
    print(f"  paired but SIZE differs            : {len(mism)}")
    for k, a, b in mism[:args.max_rows]:
        print(f"     {k[0]} {k[1]}  MT5 size={a['size']} ({a['kind']}, thr {a['threshold']})"
              f"  py size={b['size']} reason={b['reason']}")
    if only_mt5:
        print("\n  MT5-only rejections (python let these through):")
        for k in sorted(only_mt5)[:args.max_rows]:
            a = byk[k]
            p = next((r for r in py if (r["time"], r["side"]) == k), None)
            pystate = ("no evaluation at this bar" if p is None
                       else f"{p['reason']} size={p['size']} allowed={p['allowed']}")
            print(f"     {k[0]} {k[1]}  MT5 size={a['size']} {a['kind']} "
                  f"thr={a['threshold']}   python: {pystate}")
    if only_py:
        print("\n  python-only rejections (MT5 let these through):")
        for k in sorted(only_py)[:args.max_rows]:
            b = bypk[k]
            print(f"     {k[0]} {k[1]}  py size={b['size']} reason={b['reason']}")


if __name__ == "__main__":
    main()
