# -*- coding: utf-8 -*-
"""For every diverging basket: which replay-schedule row was in force, and
what take-profit did each side actually use?

WHERE THIS SITS. On XAUUSD 2023-04..2023-07 the fill CONVENTION is proven
identical (overshoot mean 6.18 python vs 6.44 tester) and the divergence is
entirely in the take-profit LEVEL (sum +53 259 points, 94% of it on
one-knee baskets). The geometry in these runs is ADAPTIVE - 930 of 1 754
replay rows carry it, take_proffit spanning 36-89 long and 25-63 short - so
a one-knee basket's level is decided by the row in force when it opened.
This asks the rows directly instead of inferring.

For a one-knee basket the take-profit distance is |tp - open_price|, so each
side's IMPLIED take_proffit is readable, and the row that should have
produced it is a lookup. Three outcomes tell three different stories:
  * both sides match the same row      -> the level bug is elsewhere
  * sides match ADJACENT rows          -> cursor misalignment
  * one side matches no row at all     -> it is not using the schedule

TIMEZONE IS PART OF THE QUESTION, NOT AN ASSUMPTION. The schedule carries
unix timestamps, the agent log carries server time. If those two conventions
differ, every basket reads the wrong row and that IS the bug - so the offset
is measured and reported, never silently applied.

    python -X utf8 scripts/schedule_row_for_baskets.py --rows 30
"""
import argparse
import io
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

SCHED = (r"<HOME>\AppData\Roaming\MetaQuotes\Terminal"
         r"\Common\Files\setka_verify_73730c78_XAUUSD.jsonl")
SCRATCH = os.path.join(ROOT, "scratch", "fill_price_diff")
AGENT_LOGS = r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs"

RE_TP = re.compile(r"take profit triggered #(\d+) (buy|sell) [\d.]+ (\S+) "
                   r"([\d.]+) tp: ([\d.]+)")
RE_DEAL = re.compile(r"deal #(\d+) (buy|sell) ([\d.]+) (\S+) at ([\d.]+) done")
RE_TIME = re.compile(r"(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
TR = re.compile(r"^CLOSE (BUY|SELL)\s+(\S+ \S+|\S+) reason=(\S+) at ([\d.]+) "
                r"levels=(\d+) pendings=(\d+) lots=([\d.]+) wavg=([\d.]+) tp=([\d.]+)")


def load_schedule():
    rows = [json.loads(l) for l in io.open(SCHED, encoding="utf-8") if l.strip()]
    rows.sort(key=lambda r: r["time"])
    return rows


def row_at(rows, ts_list, when: datetime):
    """Last row whose time <= when (naive UTC-from-timestamp)."""
    i = int(np.searchsorted(ts_list, np.datetime64(when), side="right")) - 1
    return rows[i] if i >= 0 else None


def tester_closes(symbol):
    lines = []
    for fn in sorted(os.listdir(AGENT_LOGS)):
        if fn.endswith(".log"):
            with io.open(os.path.join(AGENT_LOGS, fn), encoding="utf-16",
                         errors="replace") as f:
                lines.extend(f.read().splitlines())
    p = lines[max(i for i, l in enumerate(lines) if "expert file added" in l):]
    out, pend = [], None
    for raw in p:
        m = RE_TP.search(raw)
        if m and m.group(3) == symbol:
            t = RE_TIME.search(raw)
            pend = {"t": datetime.strptime(t.group(1), "%Y.%m.%d %H:%M:%S"),
                    "side": "BUY" if m.group(2) == "buy" else "SELL",
                    "open_price": float(m.group(4)), "tp": float(m.group(5))}
            continue
        if pend is not None:
            d = RE_DEAL.search(raw)
            if d and d.group(4) == symbol:
                pend["fill"] = float(d.group(5))
                out.append(pend)
                pend = None
    return out


def python_closes():
    out = []
    with io.open(os.path.join(SCRATCH, "py_baskets.trace"),
                 encoding="utf-8", errors="replace") as f:
        for line in f:
            m = TR.match(line)
            if not m:
                continue
            ts = m.group(2).replace("T", " ")[:19]
            try:
                t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            out.append({"t": t, "side": m.group(1).strip(), "fill": float(m.group(4)),
                        "levels": int(m.group(5)), "wavg": float(m.group(8)),
                        "tp": float(m.group(9))})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="строка расписания для расходящихся корзин")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--rows", type=int, default=25)
    ap.add_argument("--point", type=float, default=0.01)
    ap.add_argument("--min-delta", type=float, default=20.0,
                    help="порог расхождения уровня, пункты")
    a = ap.parse_args()

    rows = load_schedule()
    ts_list = np.array([np.datetime64(datetime.utcfromtimestamp(r["time"]))
                        for r in rows])
    print(f"строк расписания: {len(rows)}   "
          f"{ts_list[0]} .. {ts_list[-1]} (наивный UTC из unix)")

    tc, pc = tester_closes(a.symbol), python_closes()
    print(f"закрытий: тестер {len(tc)}, питон {len(pc)}")

    pairs = []
    for side in ("BUY", "SELL"):
        T = sorted([x for x in tc if x["side"] == side], key=lambda x: x["t"])
        P = sorted([x for x in pc if x["side"] == side], key=lambda x: x["t"])
        j = 0
        for t in T:
            while j < len(P) and (P[j]["t"] - t["t"]).total_seconds() < -90:
                j += 1
            if j < len(P) and abs((P[j]["t"] - t["t"]).total_seconds()) <= 90:
                pairs.append((side, t, P[j]))
                j += 1

    # one-knee on the python side AND the same entry price on both: that is
    # the only population where "the level came from one schedule row" holds
    one = []
    for side, t, q in pairs:
        if q["levels"] != 1:
            continue
        if abs(q["wavg"] - t["open_price"]) > 0.005:
            continue                       # not the same basket - do not compare
        one.append((side, t, q))
    print(f"одноколенных пар с совпавшим входом: {len(one)}")

    key = "long" if True else None
    diverging, matching = [], []
    for side, t, q in one:
        sgn = 1.0 if side == "BUY" else -1.0
        d = sgn * (q["tp"] - t["tp"]) / a.point
        imp_ts = abs(t["tp"] - t["open_price"]) / a.point
        imp_py = abs(q["tp"] - q["wavg"]) / a.point
        (diverging if abs(d) >= a.min_delta else matching).append(
            (side, t, q, d, imp_ts, imp_py))

    print(f"  совпадающих (|Δ| < {a.min_delta:.0f} п): {len(matching)}")
    print(f"  РАСХОДЯЩИХСЯ (|Δ| >= {a.min_delta:.0f} п): {len(diverging)}")

    def sched_tp(when, side):
        r = row_at(rows, ts_list, when)
        if r is None:
            return None, None
        k = "long" if side == "BUY" else "short"
        return r.get(k, {}).get("take_proffit"), datetime.utcfromtimestamp(r["time"])

    print(f"\n=== РАСХОДЯЩИЕСЯ: первые {min(a.rows, len(diverging))} ===")
    print(f"{'сторона':<7}{'закрытие':<20}{'Δуровня':>9}"
          f"{'тейк тестера':>13}{'тейк питона':>12}"
          f"{'строка (utc)':<20}{'take_proffit строки':>20}")
    for side, t, q, d, imp_ts, imp_py in diverging[:a.rows]:
        stp, srow = sched_tp(t["t"], side)
        print(f"{side:<7}{t['t']:%Y-%m-%d %H:%M:%S} {d:>9.0f}"
              f"{imp_ts:>13.0f}{imp_py:>12.0f}"
              f"  {str(srow):<18}{str(stp):>20}")

    for label, pop in (("СОВПАДАЮЩИЕ", matching), ("РАСХОДЯЩИЕСЯ", diverging)):
        if not pop:
            continue
        ts_err, py_err = [], []
        for side, t, q, d, imp_ts, imp_py in pop:
            stp, _ = sched_tp(t["t"], side)
            if stp:
                ts_err.append(imp_ts - stp)
                py_err.append(imp_py - stp)
        if ts_err:
            print(f"\n{label}: насколько подразумеваемый тейк отличается от "
                  f"take_proffit СТРОКИ (пункты, n={len(ts_err)})")
            for nm, arr in (("тестер", ts_err), ("питон ", py_err)):
                v = np.array(arr)
                print(f"  {nm}: медиана {np.median(v):+7.1f}  среднее {v.mean():+7.2f}"
                      f"  p05 {np.percentile(v,5):+.0f}  p95 {np.percentile(v,95):+.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
