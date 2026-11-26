# -*- coding: utf-8 -*-
"""T66: is the V-reversal a BET, or only a share? Expectancy by depth.

THE OPERATOR'S QUESTION (2026-08-12): the excursion census found that above
the capital floor 97% of excursions V-reverse. If price comes back 97% of
the time, why not watch and place a large manual bet at the right moment?

WHY A HIT RATE CANNOT ANSWER IT. We already run a system with a HUNDRED
percent win rate: T44 counted 47271 cycles and every single close was a
take-profit - the grid's realized P&L is positive by construction. The same
config over 17 real quarters of gold sums to -39 491. A win rate says
nothing until it is multiplied by what is won and what is lost.

Two more reasons the 97% is not the number to bet on:
  * it is CONDITIONAL ON SURVIVAL - "above the capital floor" is a property
    you learn after the excursion ends, not at the moment you would bet;
  * where the money is, it inverts: gold BELOW its floor continues 59% of
    the time, CADJPY 82%.

So this script does not count reversals. It plays the bet: wait until price
has run D against you, enter on the reversal, take T, stop at a further S,
and report the EXPECTANCY - p*T - (1-p)*S - costs. Events are sequential and
non-overlapping (after one resolves the next anchor starts there), which is
what an operator watching a screen would actually get, not an overlapping
sample that counts the same move many times.

No engine, no bot: a grid's state is a deterministic function of the price
path, so watching a demo bot adds nothing a barrier study cannot compute
over the whole history. The grid enters only as a yardstick - the report
marks which depths lie INSIDE the ladder's reach (where the grid is still
alive and the bet competes with it) and which lie beyond it (where the grid
is already drowning and the bet would be the rescue).

    python -X utf8 scripts/reversal_expectancy.py XAUUSD --depths 50,100,200,300,400,600
    python -X utf8 scripts/reversal_expectancy.py EURCAD --unit pip --depths 20,40,80,150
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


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


def _first_ge(arr, lo, hi, level):
    """First index in [lo, hi) where arr >= level, or -1. Chunked on purpose.

    The flat np.nonzero over the whole horizon is what made the first
    version of this sweep hopeless: a 30-day horizon is 43 200 M1 bars, a
    barrier is usually hit in the first few hundred, and gold produces tens
    of thousands of events per depth - so it scanned ~1e9 elements per
    combination and produced nothing in 2.7 hours. Growing chunks pay for
    the typical early hit and still handle the rare long wait.
    """
    i, step = lo, 512
    while i < hi:
        j = min(i + step, hi)
        hit = np.argmax(arr[i:j] >= level)
        if arr[i + hit] >= level:
            return i + int(hit)
        i = j
        step = min(step * 4, 65536)
    return -1


def _first_le(arr, lo, hi, level):
    i, step = lo, 512
    while i < hi:
        j = min(i + step, hi)
        hit = np.argmax(arr[i:j] <= level)
        if arr[i + hit] <= level:
            return i + int(hit)
        i = j
        step = min(step * 4, 65536)
    return -1


def play(high, low, close, depth, take, stop, horizon, cost):
    """Sequential non-overlapping bets on the V-reversal, both directions.

    One pass: from the current anchor, wait for price to run `depth` away
    (either side), enter AGAINST that run, then see which barrier is hit
    first within `horizon` bars. Both barriers inside one bar counts as a
    LOSS - the bar's path is unknown and the pessimistic reading is the
    only one that cannot flatter the result.

    Returns (wins, losses, timeouts, pnl_sum, holds) in price units.
    """
    n = len(close)
    i = 0
    wins = losses = timeouts = 0
    pnl = 0.0
    holds = []
    # PER DIRECTION, because the asymmetric payoff of this bet (small take,
    # bigger stop) collects DRIFT as if it were mean reversion: over a tape
    # where gold went 1800 -> 4300 the "price fell, bet up" side is paid by
    # the trend alone. If the whole edge sits on one side, it is drift.
    side_stat = {1.0: [0, 0, 0.0], -1.0: [0, 0, 0.0]}   # [bets, wins, pnl]
    while i < n - 2:
        anchor = close[i]
        j_end = min(i + horizon, n)
        d_i = _first_le(low, i, j_end, anchor - depth)
        u_i = _first_ge(high, i, j_end, anchor + depth)
        if d_i < 0 and u_i < 0:
            i += horizon                       # nothing happened; move on
            continue
        d_i = d_i if d_i >= 0 else n
        u_i = u_i if u_i >= 0 else n
        if d_i <= u_i:
            j = int(d_i)                       # price FELL -> bet it comes back UP
            side = 1.0
            entry = anchor - depth
            tgt, stp = entry + take, entry - stop
            k_end = min(j + horizon, n)
            w_abs = _first_ge(high, j, k_end, tgt)
            l_abs = _first_le(low, j, k_end, stp)
        else:
            j = int(u_i)                       # price ROSE -> bet it comes back DOWN
            side = -1.0
            entry = anchor + depth
            tgt, stp = entry - take, entry + stop
            k_end = min(j + horizon, n)
            w_abs = _first_le(low, j, k_end, tgt)
            l_abs = _first_ge(high, j, k_end, stp)
        w_i = (w_abs - j) if w_abs >= 0 else 10**9
        l_i = (l_abs - j) if l_abs >= 0 else 10**9
        # FORWARD PROGRESS IS NOT OPTIONAL (2026-08-12). Every branch below
        # used to set `i` from the resolution index alone, and a bar big
        # enough to contain BOTH the entry trigger and its barrier resolves
        # at the very bar it started on - so `i` did not move and the walk
        # span forever. It survived a six-month profile and hung the full
        # 4.5-year history, burning a core for 15 minutes with nothing to
        # show (py-spy found it parked in the trigger scan). A gap over the
        # weekend open is all it takes.
        if w_i == 10**9 and l_i == 10**9:
            # AN UNRESOLVED BET IS NOT A FREE BET (2026-08-12). This used to
            # charge the transaction cost alone, so a position still open at
            # the horizon counted as if nothing had happened - which is the
            # exact bias that makes a hanging grid look harmless until it is
            # marked. Up to 40.9% of the deep-depth bets ended this way. Mark
            # it to market at the horizon and take the loss (or gain) as it
            # actually stands.
            timeouts += 1
            gain = side * (close[k_end - 1] - entry) - cost
            pnl += gain
            side_stat[side][0] += 1
            side_stat[side][2] += gain
            i = max(k_end, i + 1)
            continue
        if w_i < l_i:                          # ties go to the loss on purpose
            wins += 1
            pnl += take - cost
            holds.append(w_i)
            side_stat[side][0] += 1
            side_stat[side][1] += 1
            side_stat[side][2] += take - cost
            i = max(j + w_i, i + 1)
        else:
            losses += 1
            pnl -= stop + cost
            holds.append(l_i)
            side_stat[side][0] += 1
            side_stat[side][2] -= stop + cost
            i = max(j + l_i, i + 1)
    return wins, losses, timeouts, pnl, holds, side_stat


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("symbol")
    ap.add_argument("--depths", default="50,100,200,300,400,600",
                    help="глубины ухода цены ДО ставки, в единицах цены")
    ap.add_argument("--take-fracs", default="0.25,0.5,1.0",
                    help="тейк как доля глубины (1.0 = полный возврат к якорю)")
    ap.add_argument("--stop-fracs", default="0.5,1.0,2.0",
                    help="стоп как доля глубины")
    ap.add_argument("--horizon-days", type=float, default=30.0)
    ap.add_argument("--cost", type=float, default=0.3,
                    help="издержки на сделку в единицах цены (спред+комиссия)")
    ap.add_argument("--ladder-reach", type=float, default=49.0,
                    help="дальнобойность лестницы для отметки в отчёте")
    ap.add_argument("--contract", type=float, default=100.0,
                    help="единиц на лот (золото 100 унций)")
    ap.add_argument("--min-events", type=int, default=30,
                    help="меньше этого числа сделок - в рейтинг не берём")
    ap.add_argument("--timeframe", default="M1")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    from dateutil.relativedelta import relativedelta

    from python_bridge import tick_cache
    from python_bridge.addon_grids import candle_bars_from_ticks
    lo, hi = cached_span(a.symbol, os.path.join(ROOT, "tick_cache"))
    if not lo:
        print(f"в кэше нет окон для {a.symbol}")
        return 2
    # Bars are built FROM THE TICKS, in half-year chunks: the M1 bar cache
    # does not cover the full span, and a single pass over ~400M gold ticks
    # would need several GB of temporaries on a machine that is also running
    # campaigns. These are our own bars (candle_bars_from_ticks is the
    # documented fallback, not the parity path) - fine for a statistical
    # study, never for an engine comparison.
    tf_minutes = {"M1": 1, "M5": 5, "M15": 15, "H1": 60}[a.timeframe]
    frames = []
    cur = datetime.fromisoformat(lo)
    end = datetime.fromisoformat(hi)
    while cur < end:
        nxt = min(cur + relativedelta(months=6), end)
        try:
            ticks = tick_cache.load_or_fetch_mmap(a.symbol, cur, nxt, require_cache=True)
            frames.append(candle_bars_from_ticks(ticks, tf_minutes))
            print(f"  бары {cur:%Y-%m-%d}..{nxt:%Y-%m-%d}: {len(frames[-1]):,}", flush=True)
        except Exception as e:                              # noqa: BLE001
            print(f"  бары {cur:%Y-%m-%d}..{nxt:%Y-%m-%d}: пропуск ({type(e).__name__})",
                  flush=True)
        cur = nxt
    if not frames:
        print("не удалось собрать ни одного бара")
        return 2
    import pandas as pd
    bars = pd.concat(frames, ignore_index=True).drop_duplicates(subset="time")
    bars = bars.sort_values("time").reset_index(drop=True)
    high = np.asarray(bars["high"].values, dtype=float)
    low = np.asarray(bars["low"].values, dtype=float)
    close = np.asarray(bars["close"].values, dtype=float)
    per_day = {"M1": 1440, "M5": 288, "M15": 96, "H1": 24}[a.timeframe]
    horizon = int(a.horizon_days * per_day)
    print(f"{a.symbol}: {lo}..{hi}, баров {len(close):,}, горизонт "
          f"{a.horizon_days:.0f} дн = {horizon:,} баров", flush=True)

    depths = [float(x) for x in a.depths.split(",")]
    tfr = [float(x) for x in a.take_fracs.split(",")]
    sfr = [float(x) for x in a.stop_fracs.split(",")]
    rows = []
    for d in depths:
        for tf in tfr:
            for sf in sfr:
                take, stop = d * tf, d * sf
                w, l, to, pnl, holds, sides = play(high, low, close, d, take,
                                                   stop, horizon, a.cost)
                n = w + l + to
                if n == 0:
                    continue
                p = w / n
                exp_price = pnl / n
                rows.append({
                    "depth": d, "take": round(take, 2), "stop": round(stop, 2),
                    "events": n, "wins": w, "losses": l, "timeouts": to,
                    "hit_rate": round(p, 4),
                    "timeout_share": round(to / n, 4),
                    "long_bets": sides[1.0][0], "long_pnl": round(sides[1.0][2], 2),
                    "short_bets": sides[-1.0][0], "short_pnl": round(sides[-1.0][2], 2),
                    "exp_per_bet_price": round(exp_price, 3),
                    "exp_per_bet_usd_per_lot": round(exp_price * a.contract, 2),
                    "total_price": round(pnl, 2),
                    "median_hold_bars": int(np.median(holds)) if holds else None,
                    "inside_ladder": d <= a.ladder_reach,
                })
                print(f"  D={d:>5.0f} T={take:>6.1f} S={stop:>6.1f} | "
                      f"n={n:>5} p={p:5.1%} | E={exp_price:>8.2f} цены "
                      f"({exp_price * a.contract:>9.2f} $/лот)", flush=True)

    out_dir = a.out or os.path.join(ROOT, "run_catalog", "T66_REVERSAL_EXPECTANCY")
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"symbol": a.symbol, "span": [lo, hi], "bars": int(len(close)),
               "horizon_days": a.horizon_days, "cost": a.cost,
               "ladder_reach": a.ladder_reach, "rows": rows},
              open(os.path.join(out_dir, f"{a.symbol}.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # A RANKING NEEDS A SAMPLE (2026-08-12). The first run of this table put
    # five D=600 rows on top - with three to five bets each. Deep triggers
    # are rare by construction, so the deepest arms will always look
    # spectacular and mean nothing; anything under --min-events is reported
    # but never ranked.
    ranked = [r for r in rows if r["events"] >= a.min_events]
    thin = len(rows) - len(ranked)
    ranked.sort(key=lambda r: -r["exp_per_bet_usd_per_lot"])
    lines = ["", f"{a.symbol}: ЛУЧШИЕ ПЯТЬ СОЧЕТАНИЙ (сделок >= {a.min_events}; "
             f"отброшено малых выборок: {thin})",
             "  D     тейк    стоп   сделок  попаданий   E $/лот  в лестнице?"]
    for r in ranked[:5]:
        lines.append(f"{r['depth']:>5.0f} {r['take']:>7.1f} {r['stop']:>7.1f} "
                     f"{r['events']:>8} {r['hit_rate']:>10.1%} "
                     f"{r['exp_per_bet_usd_per_lot']:>9.2f} "
                     f"{'ДА' if r['inside_ladder'] else 'нет':>12}")
    pos = [r for r in ranked if r["exp_per_bet_usd_per_lot"] > 0]
    lines += ["", f"сочетаний с ПОЛОЖИТЕЛЬНЫМ матожиданием: {len(pos)} из {len(ranked)} зачтённых"]
    if pos:
        inside = sum(1 for r in pos if r["inside_ladder"])
        lines.append(f"из них внутри дальнобойности лестницы ({a.ladder_reach:.0f}): {inside}")
        lines.append("Внутри лестницы ставка конкурирует с самой сеткой (та же")
        lines.append("цена, тот же возврат); ЗА её пределами сетка уже тонет, и")
        lines.append("именно там ставка была бы спасением - если она там есть.")
    else:
        lines.append("НИ ОДНОГО - доля возвратов не переживает умножения на размеры.")
    text = "\n".join(lines)
    print(text, flush=True)
    with open(os.path.join(out_dir, f"report_{a.symbol}.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
