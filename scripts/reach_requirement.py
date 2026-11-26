# -*- coding: utf-8 -*-
"""T75: how much ladder an instrument REQUIRES - screening as a calculation.

THE MECHANISM THIS SERVES (synthesis 2026-08-13). A grid predicts nothing.
While it has knees left it keeps adding volume at better prices, so the
basket's breakeven TRACKS price and the retracement it needs stays bounded
by the ladder's length. The instant the knees run out the breakeven FREEZES
and every further tick of adverse movement is permanent. That is why profit
per basket rises with depth on all three instruments measured, and why
every hang sits at the ceiling: 766 baskets of 720 831 (0.106%), none
shallower than knee 14, taking 2 964 678 while the other 720 065 earn
963 938.

So expectancy is positive exactly when THE LADDER OUTLASTS THE EXCURSION,
and both sides of that are measurable without predicting anything:

  reach     = sum of the config's own grid steps over N knees (its tier
              formulas, the same ones the engine walks)
  excursion = from any point on the tape, how far price travels in one
              direction before coming back - measured here, per instrument

The report answers the question screening currently answers by heuristic
("median quarterly run against a threshold"): what percentile of this
instrument's excursions does a given ladder survive, and how many knees
would it take to cover the 99th.

WHY BARS ARE LEGITIMATE HERE, having just been shown misleading in T74.
That test asked where a trade would FILL, and a bar's high/low is an
envelope of prices that were never simultaneously available. This one asks
how FAR price went - and for an extreme, the bar's high/low is exact. Bars
lie about fills, not about extremes.

    python -X utf8 scripts/reach_requirement.py XAUUSD \\
        --config run_catalog/T42_XAUUSD_1M/fold7_IS:73730c78 --knees 15,25,40,60,80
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


def excursions(high, low, close):
    """Non-overlapping one-way excursions: from an anchor, how far price
    travels in the direction it chose before it comes back to the anchor.

    A basket opened at the anchor is exactly this: the ladder must outlast
    the trip out, because only the return closes it. The walk is sequential
    (the next anchor starts where the last excursion ended), so no move is
    counted twice and the sample is what an operator would actually meet.
    """
    return excursion_trips(high, low, close)[0]


def excursion_trips(high, low, close):
    """The same walk as excursions() - ONE implementation - with each trip's detail:
    (peaks, directions +1 up / -1 down, anchor bar index, end bar index). The end index
    is the bar that came back to the anchor, or n when the tape ended first (an open trip).
    Added 02.11.2026 for T-632 (the tail passport needs the side of every trip)."""
    high = np.asarray(high, dtype=float).tolist()
    low = np.asarray(low, dtype=float).tolist()
    close = np.asarray(close, dtype=float).tolist()
    n = len(close)
    out, dirs, starts, ends = [], [], [], []
    i = 0
    while i < n - 1:
        anchor = close[i]
        j = i + 1
        peak = 0.0
        direction = 0
        while j < n:
            if direction == 0:
                up, dn = high[j] >= anchor, low[j] <= anchor
                if up and dn:
                    # The first bar after the anchor almost always contains it (1-minute bars are nearly
                    # gapless), and "high >= anchor first" made EVERY such trip go up: the tail of the
                    # downward excursions was never measured (rv-shared-5 H1, 30.09.2026). OHLC cannot say
                    # which side was hit first, so take the side the bar closed on (a doji: the wider
                    # side); the rule is mirror-symmetric in price.
                    if close[j] > anchor:
                        direction = 1
                    elif close[j] < anchor:
                        direction = -1
                    else:
                        direction = 1 if high[j] - anchor >= anchor - low[j] else -1
                elif up:
                    direction = 1
                elif dn:
                    direction = -1
                else:
                    j += 1
                    continue
            if direction > 0:
                peak = max(peak, high[j] - anchor)
                if low[j] <= anchor:
                    break
            else:
                peak = max(peak, anchor - low[j])
                if high[j] >= anchor:
                    break
            j += 1
        if peak > 0:
            out.append(peak)
            dirs.append(direction)
            starts.append(i)
            ends.append(j)
        i = max(j, i + 1)
    return (np.asarray(out, dtype=float), np.asarray(dirs, dtype=np.int8),
            np.asarray(starts, dtype=np.int64), np.asarray(ends, dtype=np.int64))


def hill_tail(p: np.ndarray, shares=(0.01, 0.02, 0.05)) -> dict:
    """Hill estimate of the tail index alpha, over several cut-offs.

    WHY IT IS THE DECIDING NUMBER. This strategy's whole P&L lives in the
    last thousandth of the excursion distribution: a 15-knee ladder already
    outlasts 99.89% of gold's trips, and the 0.11% it does not are what the
    account pays for. For such a structure expectancy is
        p_survive x (small harvest) - p_fail x E[excursion | excursion > reach]
    and that conditional expectation is finite ONLY if the tail decays fast
    enough. alpha is exactly that rate:
        alpha <= 1  - the mean itself diverges: NO finite ladder has positive
                      expectancy, at any capital. Not a bad config - a closed
                      architecture for this tape.
        1 < alpha <= 2 - mean exists, variance does not: expectancy is
                      computable but any sample estimate of it is unstable,
                      and backtest sums mean much less than they look like.
        alpha > 2   - finite variance, ordinary statistics apply.

    HONEST LIMITS, and they are not small. Hill assumes iid draws from a
    regularly varying tail; our excursions are sequential trips on ONE path,
    so they are neither independent nor a sample of "the market". The
    estimate is also famously sensitive to where the tail is cut, which is
    why three cut-offs are reported instead of one - a spread between them
    IS the uncertainty, not noise to be averaged away.
    """
    x = np.sort(p)[::-1]
    out = {}
    for s in shares:
        k = int(len(x) * s)
        if k < 20:
            continue
        tail = x[:k + 1]
        alpha = 1.0 / (np.log(tail[:k]).mean() - np.log(tail[k]))
        out[str(s)] = {"k": k, "alpha": round(float(alpha), 3),
                       "cut_at": round(float(tail[k]), 4)}
    return out


def ladder_reach(cfg_dict: dict, symbol: str, side: str, knees: list) -> dict:
    """Price distance the ladder spans at each knee count, from the EA's own
    tier formulas. Static geometry: in adaptive mode the engine rescales the
    step by volatility at basket open, so a live ladder is this one times a
    per-basket factor - stated, not silently ignored.

    THE ONLY implementation of ladder reach in this project (2026-08-15).
    scripts/ladder_ab.py carried a second, simplified copy - `n*step +
    add*(n-1)*n/2` - and the two disagreed by +60.3% on the buy side of
    run_catalog/T80_DEPTH_V2_VC0/EURCAD_0075de69.json. The simplified copy was
    wrong from the SECOND KNEE, not (as first suspected) from the second tier:
    `grid_level` says at which knee the per-knee add starts at all, and that
    card's grid_level_base_buy=6 keeps the first five knees at a flat 23 pips
    while the arithmetic series charges the add from knee 2. On that same card
    the second tier starts at knee 15 out of a 15-knee ladder, i.e. it
    contributes almost nothing - so a fix aimed at tiers alone would have left
    the whole error in place. Two independent copies of one formula is a bug
    class this project has now paid for three times."""
    from python_bridge import tick_cache
    pip = tick_cache.load_pip_size(symbol)
    # БЕЗ round(..., 3), как было до 15.08. Три знака - это разрешение доллара
    # золота, где пип и есть 0.01; на FX пип 0.0001, то есть округление здесь
    # грубее самого пипа и стирает до десятка пипов дальности. Результат идёт
    # не только в печать (там свой формат), но и в row["reach_by_knees"] отчёта
    # и в сравнение (p <= r) при счёте покрытия - то есть округление меняло
    # ЧИСЛО, а не вид. Округляет тот, кто печатает.
    return {k: v * pip for k, v in ladder_reach_pips(cfg_dict, symbol, side, knees).items()}


def ladder_reach_pips(cfg_dict: dict, symbol: str, side: str, knees: list) -> dict:
    """ladder_reach's core, in PIPS - no pip_size, so no symbol I/O and no way
    to apply the wrong one. Split out because the price-unit version needs the
    symbol's pip and the pip is exactly what a second caller got wrong."""
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine import tiers as engine_tiers
    cfg = SupervisorConfig(symbol=symbol, **cfg_dict)
    settings = cfg.static_engine_settings(side, None)
    dist, out = 0.0, {}
    top = max(knees)
    for lvl in range(1, top + 1):
        dist += float(engine_tiers.grid_step_pips(settings, lvl))
        if lvl in knees:
            out[lvl] = dist
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--config", default=None,
                    help="каталог:run_id - чья лестница меряется (по символу)")
    ap.add_argument("--knees", default="15,25,40,60,80")
    ap.add_argument("--side", default="sell", choices=["sell", "buy"])
    ap.add_argument("--timeframe-min", type=int, default=1)
    ap.add_argument("--chunk-months", type=int, default=6)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    from python_bridge import tick_cache
    from python_bridge.addon_grids import candle_bars_from_ticks
    knees = [int(x) for x in a.knees.split(",")]
    cfg_dict = None
    if a.config:
        cat, rid = a.config.split(":")
        from hang_side import load_config
        cfg_dict = load_config(cat, rid)

    result = {}
    for symbol in a.symbols:
        lo, hi = cached_span(symbol, os.path.join(ROOT, "tick_cache"))
        if not lo:
            print(f"{symbol}: в кэше нет окон")
            continue
        peaks = []
        cur, end = datetime.fromisoformat(lo), datetime.fromisoformat(hi)
        while cur < end:
            nxt = min(cur + relativedelta(months=a.chunk_months), end)
            try:
                ticks = tick_cache.load_or_fetch_mmap(symbol, cur, nxt, require_cache=True)
                b = candle_bars_from_ticks(ticks, a.timeframe_min)
                peaks.append(excursions(np.asarray(b["high"].values, float),
                                        np.asarray(b["low"].values, float),
                                        np.asarray(b["close"].values, float)))
            except Exception as e:                          # noqa: BLE001
                print(f"  {symbol} {cur:%Y-%m}: пропуск ({type(e).__name__})", flush=True)
            cur = nxt
        if not peaks:
            continue
        p = np.concatenate(peaks)
        pip = tick_cache.load_pip_size(symbol)
        qs = {q: float(np.percentile(p, q)) for q in (50, 75, 90, 95, 99, 99.9)}
        row = {"symbol": symbol, "span": [lo, hi], "excursions": int(p.size),
               "pip_size": pip,
               "percentiles_price": {str(k): round(v, 4) for k, v in qs.items()},
               "percentiles_pips": {str(k): round(v / pip, 1) for k, v in qs.items()},
               "max_price": round(float(p.max()), 4)}
        row["hill"] = hill_tail(p)
        row["mass_top_0_1_pct"] = round(float(
            np.sort(p)[::-1][:max(1, p.size // 1000)].sum() / p.sum()), 4)
        print(f"\n{symbol}: заходов {p.size:,}, окно {lo}..{hi}", flush=True)
        print("  перцентиль:  " + "  ".join(f"p{k}={v:,.2f}" for k, v in qs.items()), flush=True)
        print(f"  максимум {p.max():,.2f} | максимум/p99.9 = "
              f"{p.max() / max(qs[99.9], 1e-9):,.1f}", flush=True)
        if row["hill"]:
            alphas = ", ".join(f"верх {float(s) * 100:.0f}% -> alpha={v['alpha']}"
                               for s, v in row["hill"].items())
            lo_a = min(v["alpha"] for v in row["hill"].values())
            verdict = ("СРЕДНЕЕ РАСХОДИТСЯ - лестница не спасает ни при каком капитале"
                       if lo_a <= 1.0 else
                       "среднее есть, дисперсии нет - оценки по выборке неустойчивы"
                       if lo_a <= 2.0 else
                       "конечная дисперсия - обычная статистика применима")
            print(f"  хвост: {alphas}", flush=True)
            print(f"  ВЕРДИКТ ХВОСТА: {verdict}", flush=True)
        print(f"  доля хода в верхних 0.1% заходов: {row['mass_top_0_1_pct']:.1%}",
              flush=True)
        if cfg_dict is not None:
            reach = ladder_reach(cfg_dict, symbol, a.side, knees)
            row["reach_by_knees"] = {k: round(v, 6) for k, v in reach.items()}
            row["covered_percentile"] = {}
            print("  колен   дальность   покрывает заходов", flush=True)
            for k in knees:
                r = reach[k]
                share = float((p <= r).mean())
                row["covered_percentile"][str(k)] = round(share, 5)
                print(f"  {k:>5}  {r:>10,.2f}   {share:>16.2%}", flush=True)
            need = {}
            for q in (90, 95, 99, 99.9):
                target = qs[q]
                kk = next((k for k in sorted(reach) if reach[k] >= target), None)
                need[str(q)] = kk
            row["knees_needed"] = need
            print("  чтобы покрыть заход: " + ", ".join(
                f"p{q} -> {v if v else '>' + str(max(knees))} колен"
                for q, v in need.items()), flush=True)
        result[symbol] = row

    out_dir = a.out or os.path.join(ROOT, "run_catalog", "T75_REACH_REQUIREMENT")
    os.makedirs(out_dir, exist_ok=True)
    json.dump(result, open(os.path.join(out_dir, "requirement.json"), "w",
                           encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n-> {out_dir}", flush=True)
    print("ЧТО ЭТО ЗНАЧИТ: доля заходов, которые лестница ПЕРЕЖИВАЕТ, не",
          flush=True)
    print("предсказывая ничего. Непокрытый заход - это не убыток по вероятности,",
          flush=True)
    print("это замерзший безубыток и линейный рост требуемого отката.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
