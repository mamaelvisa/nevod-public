# -*- coding: utf-8 -*-
"""T74: the reversal bet priced on TICKS, with the spread it would really pay.

WHY THIS EXISTS. T66 measured the bet on M1 bars built from BID alone and
charged a flat 0.30 $ per round trip: gold, wait for a 10 $ run, bet the
reversal, take 10 / stop 20 -> 8 362 bets, 77.8% hits, +304 $/lot, both
directions profitable. The arithmetic is E = 3.34 - costs, so the edge dies
at a 3.34 $ round trip and survives any plausible spread. But "plausible"
was an assumption, and the median hold turned out to be SEVEN MINUTES -
this is a microstructure bounce, not a swing trade, and at that horizon the
cost model does all the work. A bet that trades exactly during the bursts
is a bet that trades exactly when the spread is widest.

So this run makes no cost assumption at all:
  * a LONG enters at the ASK and leaves at the BID;
  * a SHORT enters at the BID and leaves at the ASK;
  * both barriers are tested on the side that would actually close the
    position, tick by tick.
The spread is therefore paid twice per trade, at its real width at that
instant, in both 2022 (median 0.17-0.27 $) and post-Feb-2023 (0.01-0.09 $)
- the spread seam this project already documented.

Commission is the one thing still a constant (--commission per lot per
round trip); slippage is NOT modelled, and cannot be from a tick tape:
these fills assume the touch is fillable. That is stated, not hidden.

    python -X utf8 scripts/reversal_ticks.py XAUUSD --depths 10,25,50
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime

import numpy as np
from dateutil.relativedelta import relativedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _first_ge(arr, lo, hi, level):
    i, step = lo, 4096
    while i < hi:
        j = min(i + step, hi)
        hit = int(np.argmax(arr[i:j] >= level))
        if arr[i + hit] >= level:
            return i + hit
        i = j
        step = min(step * 4, 1 << 20)
    return -1


def _first_le(arr, lo, hi, level):
    i, step = lo, 4096
    while i < hi:
        j = min(i + step, hi)
        hit = int(np.argmax(arr[i:j] <= level))
        if arr[i + hit] <= level:
            return i + hit
        i = j
        step = min(step * 4, 1 << 20)
    return -1


def play_ticks(t, bid, ask, depth, take, stop, horizon_ns, commission):
    """Sequential non-overlapping reversal bets on a real bid/ask tape.

    Returns (wins, losses, timeouts, pnl_price, holds_ns, per_side).
    pnl is in PRICE units per 1.0 lot-equivalent; the caller scales by the
    contract size. Every fill is executed on the side that would really
    close the trade, so the spread is inside the number rather than beside
    it.
    """
    n = len(t)
    mid = (bid + ask) * 0.5
    i = 0
    wins = losses = timeouts = 0
    pnl = 0.0
    holds = []
    side_stat = {1.0: [0, 0, 0.0], -1.0: [0, 0, 0.0]}
    while i < n - 2:
        anchor = mid[i]
        j_end = int(np.searchsorted(t, t[i] + horizon_ns))
        j_end = min(max(j_end, i + 1), n)
        d_i = _first_le(mid, i, j_end, anchor - depth)
        u_i = _first_ge(mid, i, j_end, anchor + depth)
        if d_i < 0 and u_i < 0:
            i = j_end
            continue
        d_i = d_i if d_i >= 0 else n
        u_i = u_i if u_i >= 0 else n
        if d_i <= u_i:
            j = d_i                       # fell -> BUY the reversal
            side = 1.0
            entry = ask[j]                # a long pays the ask
            tgt, stp = entry + take, entry - stop
            k_end = min(int(np.searchsorted(t, t[j] + horizon_ns)), n)
            w_abs = _first_ge(bid, j, k_end, tgt)   # and leaves on the bid
            l_abs = _first_le(bid, j, k_end, stp)
        else:
            j = u_i                       # rose -> SELL the reversal
            side = -1.0
            entry = bid[j]                # a short receives the bid
            tgt, stp = entry - take, entry + stop
            k_end = min(int(np.searchsorted(t, t[j] + horizon_ns)), n)
            w_abs = _first_le(ask, j, k_end, tgt)   # and covers on the ask
            l_abs = _first_ge(ask, j, k_end, stp)
        w_i = w_abs if w_abs >= 0 else 1 << 60
        l_i = l_abs if l_abs >= 0 else 1 << 60
        if w_i == 1 << 60 and l_i == 1 << 60:
            k = max(k_end - 1, j)
            exit_px = bid[k] if side > 0 else ask[k]
            gain = side * (exit_px - entry) - commission
            timeouts += 1
            pnl += gain
            side_stat[side][0] += 1
            side_stat[side][2] += gain
            i = max(k_end, i + 1)
            continue
        if w_i < l_i:                     # ties go to the loss, as in T66
            k = w_i
            exit_px = bid[k] if side > 0 else ask[k]
            wins += 1
            side_stat[side][1] += 1
        else:
            k = l_i
            exit_px = bid[k] if side > 0 else ask[k]
            losses += 1
        gain = side * (exit_px - entry) - commission
        pnl += gain
        side_stat[side][0] += 1
        side_stat[side][2] += gain
        holds.append(int(t[k] - t[j]))
        i = max(k, i + 1)
    return wins, losses, timeouts, pnl, holds, side_stat


def cached_span(symbol: str, cache_dir: str) -> tuple:
    lo, hi = None, None
    pat = re.compile(rf"^{re.escape(symbol)}_(\d{{4}}-\d{{2}}-\d{{2}})_"
                     rf"(\d{{4}}-\d{{2}}-\d{{2}})_[0-9a-f]{{16}}\.parquet$")
    for p in glob.glob(os.path.join(cache_dir, f"{symbol}_*.parquet")):
        m = pat.match(os.path.basename(p))
        if not m:
            continue
        a, b = m.group(1), m.group(2)
        lo = a if lo is None or a < lo else lo
        hi = b if hi is None or b > hi else hi
    return lo, hi


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("symbol")
    ap.add_argument("--depths", default="10,25,50")
    ap.add_argument("--take-fracs", default="0.5,1.0")
    ap.add_argument("--stop-fracs", default="1.0,2.0")
    ap.add_argument("--horizon-days", type=float, default=30.0)
    ap.add_argument("--commission", type=float, default=0.0,
                    help="комиссия в единицах ЦЕНЫ на круг (спред уже внутри)")
    ap.add_argument("--contract", type=float, default=100.0)
    ap.add_argument("--chunk-months", type=int, default=6)
    ap.add_argument("--min-events", type=int, default=30)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    from python_bridge import tick_cache
    lo, hi = cached_span(a.symbol, os.path.join(ROOT, "tick_cache"))
    if not lo:
        print(f"в кэше нет окон для {a.symbol}")
        return 2
    depths = [float(x) for x in a.depths.split(",")]
    tfr = [float(x) for x in a.take_fracs.split(",")]
    sfr = [float(x) for x in a.stop_fracs.split(",")]
    horizon_ns = np.int64(a.horizon_days * 86400) * np.int64(1_000_000_000)

    acc = {}
    spread_seen = []
    cur, end = datetime.fromisoformat(lo), datetime.fromisoformat(hi)
    while cur < end:
        nxt = min(cur + relativedelta(months=a.chunk_months), end)
        try:
            ticks = tick_cache.load_or_fetch_mmap(a.symbol, cur, nxt, require_cache=True)
            t = np.asarray(ticks["time"].values).astype("datetime64[ns]").view("i8")
            bid = np.asarray(ticks["bid"].values, dtype=np.float64)
            ask = np.asarray(ticks["ask"].values, dtype=np.float64)
        except Exception as e:                              # noqa: BLE001
            print(f"  {cur:%Y-%m-%d}: пропуск ({type(e).__name__})", flush=True)
            cur = nxt
            continue
        sp = ask - bid
        spread_seen.append((str(cur.date()), float(np.median(sp)), float(np.percentile(sp, 90))))
        print(f"  {cur:%Y-%m-%d}..{nxt:%Y-%m-%d}: тиков {len(t):,}, "
              f"спред медиана {np.median(sp):.3f} p90 {np.percentile(sp, 90):.3f}", flush=True)
        for d in depths:
            for tf in tfr:
                for sf in sfr:
                    key = (d, round(d * tf, 3), round(d * sf, 3))
                    w, l, to, pnl, holds, sides = play_ticks(
                        t, bid, ask, d, key[1], key[2], horizon_ns, a.commission)
                    s = acc.setdefault(key, {"w": 0, "l": 0, "to": 0, "pnl": 0.0,
                                             "holds": [], "up": [0, 0.0], "dn": [0, 0.0]})
                    s["w"] += w; s["l"] += l; s["to"] += to; s["pnl"] += pnl
                    s["holds"] += holds
                    s["up"][0] += sides[1.0][0]; s["up"][1] += sides[1.0][2]
                    s["dn"][0] += sides[-1.0][0]; s["dn"][1] += sides[-1.0][2]
        del t, bid, ask, sp
        cur = nxt

    rows = []
    for (d, take, stop), s in sorted(acc.items()):
        n = s["w"] + s["l"] + s["to"]
        if not n:
            continue
        e = s["pnl"] / n
        rows.append({"depth": d, "take": take, "stop": stop, "events": n,
                     "wins": s["w"], "losses": s["l"], "timeouts": s["to"],
                     "hit_rate": round(s["w"] / n, 4),
                     "exp_per_bet_price": round(e, 4),
                     "exp_per_bet_usd_per_lot": round(e * a.contract, 2),
                     "median_hold_min": (int(np.median(s["holds"]) / 6e10)
                                         if s["holds"] else None),
                     "up_bets": s["up"][0], "up_pnl": round(s["up"][1], 2),
                     "dn_bets": s["dn"][0], "dn_pnl": round(s["dn"][1], 2)})
        print(f"D={d:>5.0f} T={take:>6.1f} S={stop:>6.1f} | n={n:>6} "
              f"p={s['w']/n:5.1%} | E={e * a.contract:>9.2f} $/лот", flush=True)

    out_dir = a.out or os.path.join(ROOT, "run_catalog", "T74_REVERSAL_TICKS")
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"symbol": a.symbol, "span": [lo, hi], "commission": a.commission,
               "spread_by_chunk": spread_seen, "rows": rows},
              open(os.path.join(out_dir, f"{a.symbol}.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    ranked = [r for r in rows if r["events"] >= a.min_events]
    ranked.sort(key=lambda r: -r["exp_per_bet_usd_per_lot"])
    lines = ["", f"{a.symbol}: НА ТИКАХ, СО СПРЕДОМ ВНУТРИ (сделок >= {a.min_events})",
             "  D   тейк   стоп  сделок  попад.   E $/лот  удерж.  вверх P&L   вниз P&L"]
    for r in ranked:
        lines.append(f"{r['depth']:>4.0f} {r['take']:>6.1f} {r['stop']:>6.1f} "
                     f"{r['events']:>7} {r['hit_rate']:>7.1%} "
                     f"{r['exp_per_bet_usd_per_lot']:>9.2f} "
                     f"{str(r['median_hold_min']) + ' м':>7} "
                     f"{r['up_pnl'] * a.contract:>11,.0f} {r['dn_pnl'] * a.contract:>11,.0f}")
    lines += ["",
              "Спред уплачен ДВАЖДЫ за сделку по своей фактической ширине в тот",
              "самый тик. Проскальзывание НЕ моделируется - тиковая лента не",
              "может о нём знать; эти исполнения предполагают, что касание",
              "исполнимо. Сравнивать надо со строкой Т66 на барах: если число",
              "просело незначительно - издержки были не тем, что решает."]
    text = "\n".join(lines)
    print(text, flush=True)
    with open(os.path.join(out_dir, f"report_{a.symbol}.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
