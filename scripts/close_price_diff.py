# -*- coding: utf-8 -*-
"""Close-price diff, bucketed by hour of day - is the gross gap a rollover gap?

CORRECTION THIS TOOL EXISTS TO AVOID. basket_diff.mt5_baskets() returns
first_price/last_price meaning the FIRST and LAST KNEE'S OPEN price, not the
close. Comparing python's close price against last_price is apples to
oranges and invents a 100-point "exit difference" out of ladder depth. The
tester's real close price is the fill of the deal that the take-profit
trigger names.

WHAT IT MEASURES. Every basket close on both sides, paired by side and time,
reported as python_close - tester_close in points and bucketed by SERVER
HOUR. Gold's trade break is 23:55-01:05, so a rollover artifact must show up
as the 01:xx bucket carrying the difference; a flat profile across all hours
means the gap is not a rollover effect.

    python -X utf8 scripts/close_price_diff.py
"""
import argparse
import io
import os
import re
import sys
from collections import defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

AGENT_LOGS = r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs"
SCRATCH = os.path.join(ROOT, "scratch", "fill_price_diff")

RE_TP = re.compile(r"take profit triggered #(\d+) (buy|sell) [\d.]+ (\S+) "
                   r"([\d.]+) tp: ([\d.]+)")
RE_DEAL = re.compile(r"deal #(\d+) (buy|sell) ([\d.]+) (\S+) at ([\d.]+) done")
RE_TIME = re.compile(r"(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")


def tester_closes(symbol: str) -> list[dict]:
    """Every take-profit close: time, the side of the BASKET, and the price
    the closing deal actually filled at (the deal that follows the trigger)."""
    lines: list[str] = []
    for fn in sorted(os.listdir(AGENT_LOGS)):
        if fn.endswith(".log"):
            with io.open(os.path.join(AGENT_LOGS, fn), encoding="utf-16",
                         errors="replace") as f:
                lines.extend(f.read().splitlines())
    p = lines[max(i for i, l in enumerate(lines) if "expert file added" in l):]
    out, pending = [], None
    for raw in p:
        m = RE_TP.search(raw)
        if m and m.group(3) == symbol:
            t = RE_TIME.search(raw)
            # the POSITION is buy/sell; a buy position closes with a sell deal
            pending = {"t": datetime.strptime(t.group(1), "%Y.%m.%d %H:%M:%S"),
                       "side": "BUY" if m.group(2) == "buy" else "SELL",
                       "tp": float(m.group(5))}
            continue
        if pending is not None:
            d = RE_DEAL.search(raw)
            if d and d.group(4) == symbol:
                pending["price"] = float(d.group(5))
                out.append(pending)
                pending = None
    return out


TRACE_CLOSE = re.compile(
    r"^CLOSE (BUY|SELL)\s+(\S+ \S+|\S+) reason=(\S+) at ([\d.]+) levels=(\d+)")


def python_closes(trace_path: str) -> list[dict]:
    out = []
    with io.open(trace_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = TRACE_CLOSE.match(line)
            if not m:
                continue
            ts = m.group(2).replace("T", " ")[:19]
            try:
                t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            out.append({"t": t, "side": m.group(1).strip(),
                        "price": float(m.group(4)), "reason": m.group(3),
                        "levels": int(m.group(5))})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="сверка цен ЗАКРЫТИЯ по часам суток")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--tol-sec", type=int, default=90)
    ap.add_argument("--point", type=float, default=0.01)
    a = ap.parse_args()

    tc = tester_closes(a.symbol)
    trace = os.path.join(SCRATCH, "py_baskets.trace")
    if not os.path.exists(trace):
        raise SystemExit(f"нет трассы {trace} - сначала scripts/fill_price_diff.py")
    pc = python_closes(trace)
    print(f"закрытий: тестер {len(tc)}, питон {len(pc)}")

    pairs = []
    for side in ("BUY", "SELL"):
        T = sorted([x for x in tc if x["side"] == side], key=lambda x: x["t"])
        P = sorted([x for x in pc if x["side"] == side], key=lambda x: x["t"])
        j = 0
        for t in T:
            while j < len(P) and (P[j]["t"] - t["t"]).total_seconds() < -a.tol_sec:
                j += 1
            if j < len(P) and abs((P[j]["t"] - t["t"]).total_seconds()) <= a.tol_sec:
                pairs.append((side, t, P[j]))
                j += 1
    print(f"спарено по времени (допуск {a.tol_sec} с): {len(pairs)}")
    if not pairs:
        return 0

    by_hour = defaultdict(list)
    alld = []
    for side, t, p in pairs:
        # signed in the direction of PROFIT: a BUY basket profits from a
        # higher close, a SELL basket from a lower one
        d = (p["price"] - t["price"]) / a.point
        if side == "SELL":
            d = -d
        alld.append(d)
        by_hour[t["t"].hour].append(d)

    alld.sort()
    n = len(alld)
    print(f"\nΔ цены закрытия В ПОЛЬЗУ ПИТОНА, пункты (по {n} парам):")
    print(f"  p05 {alld[int(0.05*n)]:+.0f}  p25 {alld[int(0.25*n)]:+.0f}  "
          f"медиана {alld[n//2]:+.0f}  p75 {alld[int(0.75*n)]:+.0f}  "
          f"p95 {alld[int(0.95*n)]:+.0f}   среднее {sum(alld)/n:+.1f}")

    print("\n=== ПО ЧАСАМ СЕРВЕРА (перерыв золота 23:55-01:05) ===")
    print(f"{'час':>4}{'пар':>7}{'медиана':>10}{'среднее':>10}{'сумма п':>12}")
    tot = 0.0
    for h in sorted(by_hour):
        v = sorted(by_hour[h])
        s = sum(v)
        tot += s
        mark = "  <-- перерыв" if h in (0, 1, 23) else ""
        print(f"{h:>4}{len(v):>7}{v[len(v)//2]:>10.0f}{s/len(v):>10.1f}{s:>12.0f}{mark}")
    print(f"{'итог':>4}{n:>7}{'':>10}{'':>10}{tot:>12.0f}")
    br = sum(s for h, vals in by_hour.items() if h in (0, 1, 23) for s in vals)
    print(f"\nдоля часов перерыва (23,0,1) в сумме: {br:.0f} из {tot:.0f} "
          f"({100.0*br/tot if tot else 0:.1f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
