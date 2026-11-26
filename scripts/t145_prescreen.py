#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-145 (half 2): pre-screening a pair from the excursion census, no campaign.

QUESTION. The reach gate (half 1) needs a finished campaign: it reads the
champion's own baskets. Can the SAME verdict be predicted from prices alone -
before any campaign is paid for? If yes, a (symbol, geometry family) can be
screened for the "leans on the ceiling" class at the cost of one H1 read.

PREDICTOR, from prices and geometry only: the share of H1 bars whose
DIRECTIONAL adverse move over the next 120 bars (5 trading days - the deep
basket's lifetime, same window as t033's tail scale) reaches the champion
ladder's full reach. Buy side: close[t] - min(low) forward; sell side:
max(high) forward - close[t]; a champion's number is its WORSE side, a
campaign's number the median over its fold champions (worst-fold variant
printed beside). The absolute level is NOT claimed - a window exceedance is
not a per-basket probability; RANKS are what is judged, and the prediction
in docs/tasks.yaml (T-145 detail, written before the first run) says which
rank statistics must hold.

VERIFICATION target: the measured worst-fold P(ceiling) of the same
campaigns, by reach_gate's own arithmetic, on the t033 roster (>= 8 folds).

    python -X utf8 scripts/t145_prescreen.py
    python -X utf8 scripts/t145_prescreen.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

WINDOW = 120                    # H1 bars of forward look - deep-basket life
GATE_THRESHOLD = 0.006          # reach_gate's own bar, for the П2 agreement


def forward_adverse(close, low, high, window: int):
    """(drop, rise) arrays: worst move against each side over the NEXT
    `window` bars. Forward extrema via the reversed-rolling trick."""
    import numpy as np
    import pandas as pd
    lo = pd.Series(low[::-1]).rolling(window, min_periods=1).min()[::-1]
    hi = pd.Series(high[::-1]).rolling(window, min_periods=1).max()[::-1]
    fmin = np.asarray(lo, dtype=float)
    fmax = np.asarray(hi, dtype=float)
    c = np.asarray(close, dtype=float)
    n = len(c) - window          # tail windows are truncated - drop them
    if n <= 0:
        return None, None
    return (c[:n] - fmin[1:n + 1]), (fmax[1:n + 1] - c[:n])


def h1_ohlc(symbol: str):
    import glob as g
    import pandas as pd
    best, best_span = None, -1
    for p in g.glob(os.path.join(ROOT, "tick_cache", f"{symbol}_H1_*_rates.parquet")):
        m = re.search(r"_H1_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", p)
        if not m:
            continue
        span = (int(m.group(2)[:4]) * 12 + int(m.group(2)[5:7])) - \
               (int(m.group(1)[:4]) * 12 + int(m.group(1)[5:7]))
        if span > best_span:
            best, best_span = p, span
    if best is None:
        return None
    try:
        return pd.read_parquet(best, columns=["high", "low", "close"])
    except Exception as e:                                   # noqa: BLE001
        print(f"  {symbol}: H1 повреждён ({str(e)[:60]})")
        return None


def spearman(xs, ys):
    """Rank correlation without scipy; ties get average ranks."""
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = sum((a - mx) ** 2 for a in rx) ** 0.5
    dy = sum((b - my) ** 2 for b in ry) ** 0.5
    return num / (dx * dy) if dx and dy else None


def run(window: int = WINDOW, skip_symbols=()) -> int:
    import numpy as np
    import reach_gate as RG
    import t033_coord_choice as T33

    camps = T33.wf_campaigns()
    if len(camps) < 5:
        print(f"ОТКАЗ СУДИТЬ: кампаний {len(camps)} < 5")
        return 2
    adverse_cache = {}           # symbol -> (drop, rise, pip)
    rows = []
    print(f"РОСТЕР: {len(camps)} WF-кампаний (тот же, что у t033); "
          f"окно {window} баров H1, предиктор - худшая сторона, медиана по "
          f"фолд-чемпионам"
          + (f"; исключены {','.join(skip_symbols)}" if skip_symbols else ""))
    for name, stt in camps:
        champs = [c for c in T33.fold_champions(stt) if c[2]]
        if not champs:
            continue
        symbol = T33.card_symbol(champs[0][2])
        if symbol is None or symbol in skip_symbols:
            continue
        if symbol not in adverse_cache:
            df = h1_ohlc(symbol)
            try:
                pip = T33.pip_size(symbol)
            except Exception:                                # noqa: BLE001
                pip = None
            if df is None or pip is None or len(df) < window * 3:
                print(f"  {name}: {symbol} без H1/spec - ВНЕ суда")
                adverse_cache[symbol] = None
                continue
            drop, rise = forward_adverse(df["close"], df["low"], df["high"],
                                         window)
            adverse_cache[symbol] = (drop, rise, pip)
        if adverse_cache[symbol] is None:
            continue
        drop, rise, pip = adverse_cache[symbol]
        pred_champ, meas_champ = [], []
        for _fk, _rid, path, _m in champs:
            try:
                card = json.load(open(path, encoding="utf-8"))
            except Exception:                                # noqa: BLE001
                continue
            shares = []
            for side, arr in (("buy", drop), ("sell", rise)):
                try:
                    reach, _t, _c = T33.side_axes(card["config"], symbol, side)
                except Exception:                            # noqa: BLE001
                    continue
                shares.append(float(np.mean(arr >= reach * pip)))
            if shares:
                pred_champ.append(max(shares))
            p, _n, _cap = RG.p_ceiling(card)
            if p is not None:
                meas_champ.append(p)
        if not pred_champ or not meas_champ:
            print(f"  {name}: нет предиктора или корзин - ВНЕ суда")
            continue
        rows.append((name, symbol, st.median(pred_champ), max(pred_champ),
                     max(meas_champ)))
        print(f"  {name:<28} {symbol} предиктор мед={st.median(pred_champ):.5f} "
              f"макс={max(pred_champ):.5f} измеренный worst-fold "
              f"P(упор)={max(meas_champ):.4f}")

    if len(rows) < 5:
        print(f"ОТКАЗ СУДИТЬ: пригодных кампаний {len(rows)} < 5")
        return 2
    preds = [r[2] for r in rows]
    meas = [r[4] for r in rows]
    rho = spearman(preds, meas)
    rho_max = spearman([r[3] for r in rows], meas)
    print(f"\nП1: Спирмен rho(предиктор-медиана, worst-fold P(упор)) = "
          f"{rho:.3f} (порог предсказания 0.6; вариант по максимуму "
          f"{rho_max:.3f})")

    order = sorted(rows, key=lambda r: r[2], reverse=True)
    third = max(1, (len(order) + 2) // 3)
    top = {r[0] for r in order[:third]}
    hot = [r for r in rows if r[4] > GATE_THRESHOLD]
    inside = [r for r in hot if r[0] in top]
    print(f"П2: кампаний с измеренным P(упор) > {GATE_THRESHOLD}: {len(hot)}; "
          f"в верхней трети предиктора ({third} мест): {len(inside)} "
          f"({', '.join(r[0] for r in inside) or 'никого'})")
    if hot:
        need = (len(hot) + 1) // 2
        print(f"  предсказание требовало >= {need} - "
              f"{'СБЫЛОСЬ' if len(inside) >= need else 'МИМО'}")
    print(f"П1: {'СБЫЛОСЬ' if rho is not None and rho >= 0.6 else 'МИМО'}")
    return 0


def self_test() -> int:
    import numpy as np
    # forward_adverse on a hand-checkable series: prices 5,4,3,2,1 falling.
    close = np.array([5.0, 4.0, 3.0, 2.0, 1.0])
    drop, rise = forward_adverse(close, close, close, 2)
    # t=0: min(low[1..2]) = 3 -> drop 2; t=1: min(4-..)=2 -> 2; t=2: 2.
    assert np.allclose(drop, [2.0, 2.0, 2.0]), drop
    assert np.allclose(rise, [-1.0, -1.0, -1.0]), rise
    # spearman: perfect order, perfect reverse, and a known tie case.
    assert abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-12
    assert abs(spearman([1, 2, 3, 4], [4, 3, 2, 1]) + 1.0) < 1e-12
    r = spearman([1, 1, 2], [1, 2, 3])
    assert r is not None and 0 < r < 1
    # too-short series refuses rather than judging truncated windows
    d, _ = forward_adverse(close[:2], close[:2], close[:2], 5)
    assert d is None
    print("самопроверка t145_prescreen: OK (форвард-ход руками сверен, "
          "Спирмен на эталонах, короткая серия - отказ)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--window", type=int, default=WINDOW,
                    help="форвард-окно в барах H1; значения не по умолчанию - "
                         "РАЗВЕДКА после промаха, не сверка предсказания")
    ap.add_argument("--skip-symbols", nargs="*", default=[],
                    help="исключить символы (разведка; напр. XAUUSD - "
                         "фильтр 15 отвязывает торговлю от ленты)")
    a = ap.parse_args()
    return self_test() if a.self_test else run(a.window, tuple(a.skip_symbols))


if __name__ == "__main__":
    sys.exit(main())
