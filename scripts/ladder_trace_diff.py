# -*- coding: utf-8 -*-
"""Core bug-hunt #108: diff python's op_stop ladder PLACEMENT against the
real MT5 agent log of the same pass.

The EA logs every rung it calculates (SRC_HANDLER_BASE_SHOW_CALC_STOP_ORDER:
"Отложенный ордер №<lvl> по цене <price> с лотом <lot> (шаг <step>)."), every
gap detection (SRC_HANDLER_BASE_DETECT_GAP) and every re-alignment
(SHOW_ALIGMENT_STOP_ORDER: "Отложенный ордер №<lvl> (<ticket>) <old> -> <new>").
So a stored agent log IS ground truth for rung placement - no new MT5 pass is
needed, only a python re-run with NEVOD_LADDER_TRACE set.

Usage:
    python scripts/ladder_trace_diff.py CHFJPY_s3
    python scripts/ladder_trace_diff.py CHFJPY_s3 --trace-only   # reuse trace
"""
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
MANIFEST = os.path.join(OUT, "manifest.json")
AGENTLOGS = os.path.join(OUT, "agentlogs")
SCRATCH = os.path.join(ROOT, "scratch", "ladder_trace")

# same flags guardfix_rerun.py used for the sweep's python phase
WORKER_FLAGS = ["--reference-deposit", "10000", "--grace-period-days", "5",
                "--direction", "both", "--check-stop-out",
                "--account-leverage", "500", "--stop-out-level-percent", "50.0",
                "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
                "--delay-min-ms", "0", "--delay-max-ms", "0", "--interleaved"]

RE_GAP = re.compile(r"\[(Покупка|Продажа)\]\[Предупреждение\] - Обнаружен гэп от "
                    r"([\d.]+) до ([\d.]+) \( [\d.]+ \) превышающий шаг ([\d.]+).*?"
                    r"минимальное расстояние от рынка ([\d.]+)")
RE_RUNG = re.compile(r"\[Инфо\]\[(Покупка|Продажа)\] - Отложенный ордер №(\d+) по цене "
                     r"([\d.]+) с лотом ([\d.]+) \(шаг ([\d.]+)\)")
RE_ALIGN = re.compile(r"\[Инфо\]\[(Покупка|Продажа)\] - Отложенный ордер №(\d+) "
                      r"\(\d+\) ([\d.]+) -> ([\d.]+)")
RE_TIME = re.compile(r"(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
SIDE = {"Покупка": "BUY", "Продажа": "SELL"}


RE_PASS_START = re.compile(r"([A-Z]{6}),H1: testing of Experts")
RE_FINAL_BALANCE = re.compile(r"final balance ([\d.]+)")


def select_pass(path, symbol, mt5_profit, deposit=10000.0):
    """An MT5 agent log belongs to the AGENT, not to the job: it accumulates
    every pass that agent ran, and the campaign snapshots it afterwards. 67 of
    the sweep's 72 stored logs hold more than one pass (CADCHF_s3.log: 14, of
    which only the last two are CADCHF at all), so reading a whole file mixes
    other symbols' rungs, stop-outs and final balances into the diff -
    silently, because every line looks well-formed.

    Returns the [start, end) line range of THIS job's pass: among the passes
    whose symbol matches, the one whose final balance reproduces the stored
    MT5 profit; failing that, the last matching pass (the campaign's own
    ordering - the job's pass is what it snapshotted last)."""
    lines = open(path, "r", encoding="utf-16-le", errors="replace").readlines()
    bounds = [i for i, l in enumerate(lines) if RE_PASS_START.search(l)]
    bounds.append(len(lines))
    cands = []
    for n, start in enumerate(bounds[:-1]):
        end = bounds[n + 1]
        sym = RE_PASS_START.search(lines[start]).group(1)
        if sym != symbol:
            continue
        bal = None
        for l in lines[start:end]:
            m = RE_FINAL_BALANCE.search(l)
            if m:
                bal = float(m.group(1))
        cands.append((start, end, bal))
    if not cands:
        sys.exit(f"{os.path.basename(path)}: no {symbol} pass found")
    if mt5_profit is not None:
        exact = [c for c in cands if c[2] is not None
                 and abs((c[2] - deposit) - mt5_profit) < 0.02]
        if exact:
            return exact[-1][0], exact[-1][1], len(cands)
    return cands[-1][0], cands[-1][1], len(cands)


RE_STOPOUT = re.compile(r"position stop out triggered at ([\d.]+)%")


def mt5_stop_outs(path, symbol, mt5_profit=None):
    """[(time, level_percent)] the tester itself logged for THIS job's pass -
    the ground truth a missed/false liquidation is judged against."""
    lo, hi, _ = select_pass(path, symbol, mt5_profit)
    lines = open(path, "r", encoding="utf-16-le", errors="replace").readlines()[lo:hi]
    out = []
    for raw in lines:
        m = RE_STOPOUT.search(raw)
        t = RE_TIME.search(raw)
        if m and t:
            out.append((t.group(1), float(m.group(1))))
    return out


def parse_agentlog(path, symbol, mt5_profit=None):
    """-> list of (time, side, kind, payload, extra) for THIS job's pass."""
    lo, hi, npass = select_pass(path, symbol, mt5_profit)
    print(f"[log] {os.path.basename(path)}: {npass} {symbol} pass(es) in file; "
          f"using lines {lo}-{hi}")
    lines = open(path, "r", encoding="utf-16-le", errors="replace").readlines()[lo:hi]
    events = []
    for raw in lines:
        if "Отложенный ордер" not in raw and "Обнаружен гэп" not in raw:
            continue
        if "Alert:" in raw:          # the EA logs each alert twice
            continue
        tm = RE_TIME.search(raw)
        if not tm:
            continue
        t = tm.group(1)
        m = RE_RUNG.search(raw)
        if m:
            events.append((t, SIDE[m.group(1)], "rung",
                           (int(m.group(2)), float(m.group(3)),
                            float(m.group(4)), float(m.group(5))), {}))
            continue
        m = RE_ALIGN.search(raw)
        if m:
            events.append((t, SIDE[m.group(1)], "align",
                           (int(m.group(2)), float(m.group(3)), float(m.group(4))), {}))
            continue
        m = RE_GAP.search(raw)
        if m:
            events.append((t, SIDE[m.group(1)], "gap",
                           (float(m.group(2)), float(m.group(3)), float(m.group(4))),
                           {"mindist": float(m.group(5))}))
    return events


# the engine traces numpy datetime64 ("2024-08-05T07:22:01.123000000") - one
# token, normalised to the agent log's "2024.08.05 07:22:01" by _pytime()
_T = r"(\S+)"
RE_PY_GAP = re.compile(_T + r" (BUY |SELL) GAP from ([\d.]+) to ([\d.]+) step ([\d.]+) "
                       r"mindist ([\d.]+) adjusted ([\d.]+) \| orders=(\d+) pendings=(\d+) "
                       r"next_lvl=(\d+) ea_start_lvl=(\d+)")
RE_PY_RUNG = re.compile(_T + r"   rung #(\d+) price ([\d.]+) lot ([\d.]+) step ([\d.]+)")
RE_PY_ALIGN = re.compile(_T + r" (BUY |SELL) ALIGN #(\d+) ([\d.]+) -> ([\d.]+)")


def _pytime(raw: str) -> str:
    date, _, clock = raw.partition("T")
    return f"{date.replace('-', '.')} {clock.split('.')[0]}"


def parse_pytrace(path):
    events, side = [], None
    for raw in open(path, "r", encoding="utf-8"):
        raw = raw.rstrip("\n")
        m = RE_PY_GAP.match(raw)
        if m:
            side = m.group(2).strip()
            events.append((_pytime(m.group(1)), side, "gap",
                           (float(m.group(3)), float(m.group(4)), float(m.group(5))),
                           {"mindist": float(m.group(6)), "adjusted": float(m.group(7)),
                            "orders": int(m.group(8)), "pendings": int(m.group(9)),
                            "next_lvl": int(m.group(10)), "ea_start_lvl": int(m.group(11))}))
            continue
        m = RE_PY_RUNG.match(raw)
        if m:
            events.append((_pytime(m.group(1)), side, "rung",
                           (int(m.group(2)), float(m.group(3)),
                            float(m.group(4)), float(m.group(5))), {}))
            continue
        m = RE_PY_ALIGN.match(raw)
        if m:
            events.append((_pytime(m.group(1)), m.group(2).strip(), "align",
                           (int(m.group(3)), float(m.group(4)), float(m.group(5))), {}))
    return events


def run_python(key, trace_path, probe_times=None, probe_out=None):
    man = json.load(open(MANIFEST, encoding="utf-8"))
    job = next(j for j in man["jobs"] if j["key"] == key)
    os.makedirs(SCRATCH, exist_ok=True)
    cfg_path = os.path.join(SCRATCH, f"{key}.cfg.json")
    json.dump({**job["cfg"], "__symbol__": job["symbol"]}, open(cfg_path, "w"))
    env = dict(os.environ, NEVOD_LADDER_TRACE=trace_path)
    if probe_times:
        # MT5's own stop-out instants, ISO-ised for np.datetime64
        env["NEVOD_STOPOUT_PROBE"] = ",".join(
            t.replace(".", "-", 2).replace(" ", "T") for t in probe_times)
        env["NEVOD_STOPOUT_PROBE_OUT"] = probe_out
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg_path, job["symbol"], man["date_from"], man["date_to"], *WORKER_FLAGS]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, env=env, timeout=7200)
    if r.returncode != 0:
        sys.exit(f"worker failed:\n{r.stderr[-3000:]}")
    payload = json.loads(r.stdout.strip().splitlines()[-1])
    return _py_liquidation(payload), _post_liquidation_cycles(payload)


def _py_liquidation(payload):
    """metrics.net_profit_liquidation, NOT a sum over payload["cycles"] -
    see year_verify_campaign._py_liquidation for the incident this mirrors.
    The worker computes metrics on the TRUNCATED run while the payload keeps
    the FULL cycle list, so summing cycles resurrects an account that was
    already liquidated (that artifact alone produced six of the sweep's worst
    'divergences'). The cycle sum stays only as a no-metrics fallback."""
    metrics = payload.get("metrics") or {}
    if "net_profit_liquidation" in metrics:
        return float(metrics["net_profit_liquidation"])
    return sum(c["profit"] for c in payload.get("cycles", []))


def _post_liquidation_cycles(payload):
    """How many cycles the payload holds beyond the truncated run - >0 means
    python DID stop out and everything after it is post-liquidation fiction."""
    metrics = payload.get("metrics") or {}
    if "trades" not in metrics:
        return 0
    closed = sum(1 for c in payload.get("cycles", []) if c.get("closed"))
    return max(0, closed - int(metrics["trades"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("--side", default="BUY", choices=["BUY", "SELL", "both"])
    ap.add_argument("--trace-only", action="store_true",
                    help="reuse an existing trace file instead of re-running python")
    args = ap.parse_args()

    os.makedirs(SCRATCH, exist_ok=True)
    trace_path = os.path.join(SCRATCH, f"{args.key}.trace.txt")
    probe_path = os.path.join(SCRATCH, f"{args.key}.stopout.txt")

    man0 = json.load(open(MANIFEST, encoding="utf-8"))
    sym0 = next(j["symbol"] for j in man0["jobs"] if j["key"] == args.key)
    st0 = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))
    prof0 = st0["mt5_results"].get(args.key, {}).get("result", {}).get("profit")
    breaches = mt5_stop_outs(os.path.join(AGENTLOGS, f"{args.key}.log"), sym0, prof0)
    if breaches:
        print(f"[mt5] tester logged {len(breaches)} stop-out lines; first "
              f"{breaches[0][0]} at {breaches[0][1]}%")

    if not args.trace_only:
        for p in (trace_path, probe_path):
            if os.path.exists(p):
                os.remove(p)
        liq, ghost = run_python(args.key, trace_path,
                                probe_times=[breaches[0][0]] if breaches else None,
                                probe_out=probe_path)
        print(f"[py] {args.key} net_profit_liquidation = {liq:.2f}"
              + (f"   (python STOPPED OUT - {ghost} post-liquidation cycles in "
                 f"the payload, excluded)" if ghost else ""))
        print(f"[mt5] stored profit = {prof0}")
    if os.path.exists(probe_path):
        print(open(probe_path, encoding="utf-8").read())

    man = json.load(open(MANIFEST, encoding="utf-8"))
    symbol = next(j["symbol"] for j in man["jobs"] if j["key"] == args.key)
    state = json.load(open(os.path.join(OUT, "state.json"), encoding="utf-8"))
    mt5_profit = state["mt5_results"].get(args.key, {}).get("result", {}).get("profit")
    print(f"[mt5] stored profit for {args.key} = {mt5_profit}")

    py = parse_pytrace(trace_path)
    mt5 = parse_agentlog(os.path.join(AGENTLOGS, f"{args.key}.log"), symbol, mt5_profit)
    if args.side != "both":
        py = [e for e in py if e[1] == args.side]
        mt5 = [e for e in mt5 if e[1] == args.side]

    print(f"\n{'':22}{'MT5':<44}| python")
    print("-" * 110)
    # align the two streams on gap events (same tick time in both)
    def fmt(e):
        kind, p = e[2], e[3]
        if kind == "gap":
            return (f"GAP {p[0]:.3f}->{p[1]:.3f} step {p[2]:.3f} "
                    f"mindist {e[4].get('mindist', float('nan')):.3f}")
        if kind == "rung":
            return f"  rung #{p[0]:<3} @ {p[1]:.3f} lot {p[2]:.3f} step {p[3]:.3f}"
        return f"  align #{p[0]:<3} {p[1]:.3f} -> {p[2]:.3f}"

    i = j = 0
    while i < len(mt5) or j < len(py):
        a = mt5[i] if i < len(mt5) else None
        b = py[j] if j < len(py) else None
        ta = a[0] if a else "￿"
        tb = b[0] if b else "￿"
        if a and (not b or ta <= tb):
            left, tshow = fmt(a), ta
            if b and abs_close(ta, tb):
                print(f"{tshow:<21} {left:<52}| {fmt(b)}")
                i += 1
                j += 1
                continue
            print(f"{tshow:<21} {left:<52}|")
            i += 1
        else:
            print(f"{tb:<21} {'':<52}| {fmt(b)}")
            j += 1


def abs_close(ta, tb, secs=90):
    from datetime import datetime
    try:
        da = datetime.strptime(ta, "%Y.%m.%d %H:%M:%S")
        db = datetime.strptime(tb, "%Y.%m.%d %H:%M:%S")
    except ValueError:
        return False
    return abs((da - db).total_seconds()) <= secs


if __name__ == "__main__":
    main()
