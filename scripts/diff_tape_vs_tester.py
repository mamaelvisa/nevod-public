# -*- coding: utf-8 -*-
"""Compare OUR tick cache against the tester's own quotes, quote by quote.

WHY. On XAUUSD 2023-04..2023-07 the two engines trade the same positions
(4 890 knees vs 4 912 round trips) and split as: gross +4 585 python against
+1 399 tester, costs -3 380 against -2 467. The gross gap is the target, and
before hunting a fill-side convention it is worth asking the cheaper
question - do the two sides even see the same prices?

The tester prints the bid/ask pair at every order attempt:

    Trade  2023.04.11 23:32:48   market sell 0.02 XAUUSD (2003.16 / 2003.18)

That is a free, timestamped sample of the tester's own tape. This script
pulls every such line out of the last pass and looks the same instants up in
tick_cache, reporting where the two disagree.

    python -X utf8 scripts/diff_tape_vs_tester.py
    python -X utf8 scripts/diff_tape_vs_tester.py --symbol XAUUSD --sample 400
"""
import argparse
import io
import os
import re
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

AGENT_LOGS = r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs"
QUOTE = re.compile(
    r"(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})\s+market (buy|sell) [\d.]+ (\S+) "
    r"\(([\d.]+) / ([\d.]+)\)")


def tester_quotes(symbol: str) -> list[dict]:
    """Bid/ask the tester itself printed, last pass only, across the
    midnight log rotation (MT5 splits a pass that straddles it)."""
    lines: list[str] = []
    for fn in sorted(os.listdir(AGENT_LOGS)):
        if fn.endswith(".log"):
            with io.open(os.path.join(AGENT_LOGS, fn), encoding="utf-16",
                         errors="replace") as f:
                lines.extend(f.read().splitlines())
    starts = [i for i, l in enumerate(lines) if "expert file added" in l]
    if not starts:
        raise SystemExit("начало прохода в логах не найдено")
    out = []
    for l in lines[starts[-1]:]:
        m = QUOTE.search(l)
        if m and m.group(3) == symbol:
            out.append({"t": datetime.strptime(m.group(1), "%Y.%m.%d %H:%M:%S"),
                        "bid": float(m.group(4)), "ask": float(m.group(5))})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="наша лента против ленты тестера")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--from", dest="a", default="2023-04-01")
    ap.add_argument("--to", dest="b", default="2023-07-01")
    ap.add_argument("--sample", type=int, default=300, help="сколько точек сверять")
    ap.add_argument("--tol-points", type=float, default=1.0,
                    help="допуск в пунктах (у золота пункт = 0.01)")
    args = ap.parse_args()

    q = tester_quotes(args.symbol)
    print(f"котировок тестера в логе: {len(q)}")
    if not q:
        raise SystemExit("тестер не напечатал ни одной пары bid/ask")
    print(f"  первая {q[0]['t']}   последняя {q[-1]['t']}")
    sp = sorted((x["ask"] - x["bid"]) for x in q)
    print(f"  спред тестера, пункты: мин {sp[0]*100:.0f} "
          f"медиана {sp[len(sp)//2]*100:.0f} макс {sp[-1]*100:.0f}")

    from python_bridge import tick_cache
    df = tick_cache.load_or_fetch(args.symbol, datetime.fromisoformat(args.a),
                                  datetime.fromisoformat(args.b), require_cache=True)
    print(f"тиков в нашем кэше: {len(df):,}")
    times = df["time"].values
    bids = df["bid"].values
    asks = df["ask"].values

    import numpy as np
    step = max(1, len(q) // args.sample)
    sample = q[::step]
    rows, bad_bid, bad_ask, missing = [], 0, 0, 0
    tol = args.tol_points / 100.0
    for x in sample:
        # last tick at or before the printed second
        ts = np.datetime64(x["t"])
        i = int(np.searchsorted(times, ts, side="right")) - 1
        if i < 0:
            missing += 1
            continue
        dt = (ts - times[i]) / np.timedelta64(1, "s")
        db = bids[i] - x["bid"]
        da = asks[i] - x["ask"]
        if abs(db) > tol:
            bad_bid += 1
        if abs(da) > tol:
            bad_ask += 1
        rows.append((x["t"], x["bid"], x["ask"], float(bids[i]), float(asks[i]),
                     db, da, dt))

    n = len(rows)
    print(f"\nсверено точек: {n} (пропущено {missing})")
    print(f"  bid расходится больше {args.tol_points:.0f} пункта: {bad_bid} "
          f"({100.0*bad_bid/max(n,1):.1f}%)")
    print(f"  ask расходится больше {args.tol_points:.0f} пункта: {bad_ask} "
          f"({100.0*bad_ask/max(n,1):.1f}%)")
    if rows:
        dbs = sorted(r[5] for r in rows)
        das = sorted(r[6] for r in rows)
        lag = sorted(r[7] for r in rows)
        print(f"  сдвиг bid, пункты: p05 {dbs[int(0.05*n)]*100:+.0f} "
              f"медиана {dbs[n//2]*100:+.0f} p95 {dbs[int(0.95*n)]*100:+.0f}")
        print(f"  сдвиг ask, пункты: p05 {das[int(0.05*n)]*100:+.0f} "
              f"медиана {das[n//2]*100:+.0f} p95 {das[int(0.95*n)]*100:+.0f}")
        print(f"  отставание нашего тика от секунды заявки: медиана "
              f"{lag[n//2]:.1f} c, p95 {lag[int(0.95*n)]:.1f} c")

    print(f"\n=== первые 15 сверок ===")
    print(f"{'время':<20}{'bid тестера':>12}{'bid наш':>12}{'Δ пункт':>9}"
          f"{'ask тестера':>12}{'ask наш':>12}{'Δ пункт':>9}{'лаг с':>7}")
    for r in rows[:15]:
        print(f"{r[0]:%Y-%m-%d %H:%M:%S} {r[1]:>12.2f}{r[3]:>12.2f}{r[5]*100:>9.0f}"
              f"{r[2]:>12.2f}{r[4]:>12.2f}{r[6]*100:>9.0f}{r[7]:>7.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
