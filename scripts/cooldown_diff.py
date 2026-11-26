# -*- coding: utf-8 -*-
"""Diff python's spread/vol cooldown ARMS against the EA's own, from a stored
agent log.

Why arms and not trips: the EA logs one line per ARM and nothing at all while
a pause merely blocks, so arms are the only events the two sides can be
paired on 1:1 -

    Спред 203 выше разрешенного 60. Пауза 30 сек, до 2024.07.01 00:15:31.
    Размер свечи 35.000000 выше разрешенного 20. Пауза 120 сек, до 2024.08.05 09:37:29.

Both numbers are POINTS (the EA pre-multiplies its pip inputs by
bit_multiplier), and so is python's side via NEVOD_COOLDOWN_TRACE.

What this is for (core #108 UPDATE 12's handoff): AUDNZD_s4's whole gap is a
first order python opens 23 minutes early, and the log shows the real blocker
is the shared vol cooldown re-arming across that window while python's chain
had already released. A cooldown chain is SEQUENTIAL - each arm decides when
the next evaluation happens, which decides the next arm - so the finding is
never a count, it is the FIRST arm that differs. Read --chain output, not the
summary, when a window is under investigation.

Usage:
    python scripts/cooldown_diff.py AUDNZD_s4
    python scripts/cooldown_diff.py AUDNZD_s4 --chain --from "2024.08.05 08:50" --to "2024.08.05 10:10"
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
RE_VOL = re.compile(r"Размер свечи ([\d.]+) выше разрешенного (\d+)\. "
                    r"Пауза (\d+) сек, до (\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
RE_SPR = re.compile(r"Спред (\d+) выше разрешенного (\d+)\. "
                    r"Пауза (\d+) сек, до (\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
RE_PY = re.compile(r"^(\S+) (VOL|SPR) (BUY |SELL) value=(\S+) thr=(\S+) "
                   r"timing=(\d+) until=(\S+)")


def _iso_to_log(ts: str) -> str:
    """2024-08-05T09:37:29.123000000 -> 2024.08.05 09:37:29 (the EA truncates
    its own timestamps to whole seconds, so compare on seconds)."""
    date, _, clock = ts.partition("T")
    return f"{date.replace('-', '.')} {clock.split('.')[0]}"


def mt5_arms(key, symbol, mt5_profit):
    lo, hi, _ = select_pass(os.path.join(AGENTLOGS, f"{key}.log"), symbol, mt5_profit)
    lines = open(os.path.join(AGENTLOGS, f"{key}.log"), "r",
                 encoding="utf-16-le", errors="replace").readlines()[lo:hi]
    out = []
    for raw in lines:
        t = RE_TIME.search(raw)
        if not t:
            continue
        m = RE_VOL.search(raw)
        gate = "VOL"
        if not m:
            m = RE_SPR.search(raw)
            gate = "SPR"
        if not m:
            continue
        out.append({"time": t.group(1), "gate": gate, "value": float(m.group(1)),
                    "thr": float(m.group(2)), "timing": int(m.group(3)),
                    "until": m.group(4)})
    return out


def py_arms(path):
    out = []
    for raw in open(path, encoding="utf-8"):
        m = RE_PY.match(raw.rstrip("\n"))
        if not m:
            continue
        out.append({"time": _iso_to_log(m.group(1)), "gate": m.group(2),
                    "side": m.group(3).strip(), "value": float(m.group(4)),
                    "thr": float(m.group(5)), "timing": int(m.group(6)),
                    "until": _iso_to_log(m.group(7))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("--trace", default=None)
    ap.add_argument("--from", dest="t_from", default=None)
    ap.add_argument("--to", dest="t_to", default=None)
    ap.add_argument("--chain", action="store_true",
                    help="print both arm streams merged in time order - the "
                         "only useful view inside a window under investigation")
    ap.add_argument("--max-rows", type=int, default=40)
    args = ap.parse_args()

    man = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    job = next(j for j in man["jobs"] if j["key"] == args.key)
    st = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))
    prof = st["mt5_results"].get(args.key, {}).get("result", {}).get("profit")
    cfg = job["cfg"]

    mt5 = mt5_arms(args.key, job["symbol"], prof)
    trace = args.trace or os.path.join(ROOT, "scratch", "cooldown", f"{args.key}.trace.txt")
    py = py_arms(trace)
    if args.t_from:
        mt5 = [r for r in mt5 if r["time"] >= args.t_from]
        py = [r for r in py if r["time"] >= args.t_from]
    if args.t_to:
        mt5 = [r for r in mt5 if r["time"] <= args.t_to]
        py = [r for r in py if r["time"] <= args.t_to]

    print(f"{args.key}  VolCandleMaxSize={cfg['vol_candle_max_size']} pips on "
          f"{cfg['vol_candle_tf_minutes']}m, pause {cfg['vol_stop_trade_timing']}s | "
          f"MaxSpread={cfg['max_spread']}, pause {cfg['max_spread_stop_trading_timing']}s")
    print(f"  MT5 arms    : {len(mt5):>5}   {Counter(r['gate'] for r in mt5)}")
    print(f"  python arms : {len(py):>5}   {Counter(r['gate'] for r in py)}")

    if args.chain:
        rows = ([{**r, "src": "MT5"} for r in mt5] + [{**r, "src": "py "} for r in py])
        rows.sort(key=lambda r: (r["time"], r["src"]))
        print("\n  time                 src  gate value  thr  pause -> until")
        for r in rows[:args.max_rows * 4]:
            side = f" {r.get('side', '')}" if r.get("side") else ""
            print(f"  {r['time']}  {r['src']}  {r['gate']}  {r['value']:>5.0f} "
                  f"{r['thr']:>4.0f}  {r['timing']:>4}s -> {r['until']}{side}")
        return

    mkey = {(r["time"], r["gate"]) for r in mt5}
    pkey = {(r["time"], r["gate"]) for r in py}
    both, only_mt5, only_py = mkey & pkey, mkey - pkey, pkey - mkey
    print(f"\n  armed at the same second, same gate : {len(both)}")
    print(f"  MT5 armed, python did NOT           : {len(only_mt5)}")
    print(f"  python armed, MT5 did NOT           : {len(only_py)}")

    byk = {(r["time"], r["gate"]): r for r in mt5}
    bypk = {(r["time"], r["gate"]): r for r in py}
    vmis = [k for k in sorted(both) if abs(byk[k]["value"] - bypk[k]["value"]) > 0.5]
    umis = [k for k in sorted(both) if byk[k]["until"] != bypk[k]["until"]]
    print(f"  paired but the MEASURED VALUE differs: {len(vmis)}")
    print(f"  paired but the DEADLINE differs      : {len(umis)}")
    for k in vmis[:args.max_rows]:
        print(f"     {k[0]} {k[1]}  MT5 {byk[k]['value']:.0f} vs py {bypk[k]['value']:.0f}"
              f"  (thr {byk[k]['thr']:.0f})")
    for k in umis[:args.max_rows]:
        print(f"     {k[0]} {k[1]}  until MT5 {byk[k]['until']} vs py {bypk[k]['until']}")

    # A chain diverges once and then drifts, so the FIRST unpaired arm is the
    # finding and everything after it is consequence - print it explicitly
    # rather than leaving it in a sorted set (UPDATE 7's lesson: read the rows
    # the counter did not match).
    first = sorted(only_mt5 | only_py)[:args.max_rows]
    if first:
        print("\n  first unpaired arms, in time order:")
        for k in first:
            src = "MT5-only" if k in only_mt5 else "py-only "
            r = byk[k] if k in only_mt5 else bypk[k]
            print(f"     {k[0]} {k[1]}  {src}  value={r['value']:.0f} thr={r['thr']:.0f}"
                  f" -> until {r['until']}")


if __name__ == "__main__":
    main()
