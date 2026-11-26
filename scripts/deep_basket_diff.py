# -*- coding: utf-8 -*-
"""Basket-to-basket diff that does NOT drift on multi-knee baskets.

THE PAIRING BUG THIS REPLACES. The tester closes per POSITION (4 891 lines)
and python per BASKET (3 356). Walking the two streams in step consumes one
tester line per python basket, so every multi-knee basket shifts the cursor -
which is why close_price_diff still showed an +85 point tail where the
entry-checked comparison showed exactly zero divergence on 1 883 pairs.
Those tails were the tool, not the engine.

Here the tester's positions are folded into baskets first
(basket_diff.mt5_baskets: a basket runs from the first open to the moment
that side's open count returns to zero), and only then are baskets paired
with python's - by side and close time. Depth is then comparable, which is
the whole point: 1 470-odd multi-knee baskets have never been checked once.

    python -X utf8 scripts/deep_basket_diff.py
    python -X utf8 scripts/deep_basket_diff.py --min-levels 2 --rows 30
"""
import argparse
import io
import os
import re
import sys
from collections import Counter
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

SCRATCH = os.path.join(ROOT, "scratch", "fill_price_diff")
TR = re.compile(r"^CLOSE (BUY|SELL)\s+(\S+ \S+|\S+) reason=(\S+) at ([\d.]+) "
                r"levels=(\d+) pendings=(\d+) lots=([\d.]+) wavg=([\d.]+) tp=([\d.]+)")


def python_baskets():
    out = []
    with io.open(os.path.join(SCRATCH, "py_baskets.trace"),
                 encoding="utf-8", errors="replace") as f:
        cur = None
        for line in f:
            m = TR.match(line)
            if m:
                ts = m.group(2).replace("T", " ")[:19]
                try:
                    t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    cur = None
                    continue
                cur = {"t": t, "side": m.group(1).strip(), "close": float(m.group(4)),
                       "levels": int(m.group(5)), "lots": float(m.group(7)),
                       "wavg": float(m.group(8)), "tp": float(m.group(9)),
                       "orders": []}
                out.append(cur)
            elif cur is not None and line.startswith("   ORD"):
                o = re.match(r"\s+ORD lvl=(\d+) lot=([\d.]+) open=([\d.]+)", line)
                if o:
                    cur["orders"].append((int(o.group(1)), float(o.group(2)),
                                          float(o.group(3))))
    return out


def _dt(v):
    s = str(v).replace("T", " ")[:19].replace(".", "-", 2)
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="сверка корзин без сноса на глубоких")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--mt5-profit", type=float, default=-1068.2)
    ap.add_argument("--tol-sec", type=int, default=120)
    ap.add_argument("--min-levels", type=int, default=1)
    ap.add_argument("--rows", type=int, default=20)
    ap.add_argument("--point", type=float, default=0.01)
    a = ap.parse_args()

    from basket_diff import mt5_baskets
    mb = mt5_baskets(os.path.join(SCRATCH, "agent_combined.log"),
                     a.symbol, a.mt5_profit)
    pb = python_baskets()
    for s in ("BUY", "SELL"):
        print(f"{s}: тестер {len(mb.get(s, []))} корзин, "
              f"питон {sum(1 for x in pb if x['side'] == s)}")

    pairs = []
    for side in ("BUY", "SELL"):
        T = sorted([x for x in mb.get(side, []) if _dt(x.get("close_time"))],
                   key=lambda x: _dt(x["close_time"]))
        P = sorted([x for x in pb if x["side"] == side], key=lambda x: x["t"])
        j = 0
        for t in T:
            tt = _dt(t["close_time"])
            while j < len(P) and (P[j]["t"] - tt).total_seconds() < -a.tol_sec:
                j += 1
            if j < len(P) and abs((P[j]["t"] - tt).total_seconds()) <= a.tol_sec:
                pairs.append((side, t, P[j], tt))
                j += 1
    print(f"\nспарено корзин: {len(pairs)}")

    dl = Counter()
    same_depth = []
    for side, t, q, tt in pairs:
        tl = int(t.get("levels") or 0)
        dl[q["levels"] - tl] += 1
        if q["levels"] == tl:
            same_depth.append((side, t, q, tt))
    print("разница ГЛУБИНЫ (питон - тестер):")
    for k in sorted(dl):
        print(f"   {k:+3d} колен: {dl[k]:>5}")
    print(f"глубина совпала у {len(same_depth)} из {len(pairs)}")

    deep = [x for x in same_depth if x[2]["levels"] >= a.min_levels]
    print(f"\nиз них с колен >= {a.min_levels}: {len(deep)}")
    if not deep:
        return 0

    dclose, dfirst, dlots = [], [], []
    for side, t, q, tt in deep:
        sgn = 1.0 if side == "BUY" else -1.0
        dclose.append(sgn * (q["close"] - float(t.get("last_price") or 0)) / a.point)
        dfirst.append((q["orders"][0][2] - float(t.get("first_price") or 0)) / a.point
                      if q["orders"] else 0.0)
        dlots.append(q["lots"] - float(t.get("lots") or 0))
    for nm, arr in (("Δ ПЕРВОГО ВХОДА", dfirst), ("Δ ЛОТОВ корзины", dlots)):
        v = np.array(arr)
        print(f"\n{nm} (n={len(v)}): медиана {np.median(v):+.3f}  "
              f"среднее {v.mean():+.3f}  |Δ|>0.005: "
              f"{100.0*(np.abs(v) > 0.005).mean():.1f}%")

    bad = [(side, t, q, tt) for (side, t, q, tt), d in zip(deep, dfirst)
           if abs(d) > 0.5]
    print(f"\nглубоких корзин с РАЗОШЕДШИМСЯ первым входом: {len(bad)} из {len(deep)}")
    print(f"\n=== первые {min(a.rows, len(bad))} ===")
    print(f"{'сторона':<7}{'закрытие':<20}{'колен':>6}"
          f"{'вход тестера':>13}{'вход питона':>12}{'Δ п':>7}"
          f"{'лоты тест':>10}{'лоты пит':>9}")
    for side, t, q, tt in bad[:a.rows]:
        print(f"{side:<7}{tt:%Y-%m-%d %H:%M:%S} {q['levels']:>6}"
              f"{float(t.get('first_price') or 0):>13.2f}{q['orders'][0][2]:>12.2f}"
              f"{(q['orders'][0][2]-float(t.get('first_price') or 0))/a.point:>7.0f}"
              f"{float(t.get('lots') or 0):>10.2f}{q['lots']:>9.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
