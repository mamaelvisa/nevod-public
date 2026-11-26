# -*- coding: utf-8 -*-
"""T-409 п.4: ПРАВИЛО НА ЯРУСНУЮ ЦЕЛЬ, ВЫВЕДЕННОЕ ИЗ МЕХАНИЗМА - потолок D на глубоких коленах.

МЕХАНИЗМ (FINDINGS T-409.1). Корзина глубины N виснет, когда нужный откат R(N) - от колена N до цели выхода -
велик против месячной досягаемости ленты: D = R / досягаемость объясняет фатальность между символами на всех
глубинах (rho до +0.83), и сила его в ленте - лестница в пипсах под ленту не подстроена. Внутри AUDCAD: D 0.6 -
фатальных 3.6-6.2%, D 0.8-1.0 - уже 15-19%.

ПРАВИЛО, НАЗВАННОЕ ДО ПРОГОНА. Цель выхода на N ордерах ограничивается сверху так, чтобы D(N) не превышал
D_STAR = 0.6: tp_cap(N) = D_STAR x досягаемость - (расстояние от колена N до безубытка лестницы). Цель не
опускается ниже TP_FLOOR пипса (отрицательная ярусная цель - открытый дефект T-383) и не поднимается выше
собственной цели конфига. Советник держит цель как ярусную линию: tp(n) = база + поправка x (n + 1 - колено
старта) с ЦЕЛОЙ поправкой; правило подбирает (колено старта, поправку) так, чтобы линия нигде не превысила
потолок в пределах досягаемой глубины, - подгонка к ИЗВЕСТНОЙ цели, не к исходу.

ОТКУДА ДОСЯГАЕМОСТЬ - ТОЛЬКО ИЗ ДРУГОЙ ПОЛОВИНЫ ОКНА. Рука rule_a считает досягаемость по первой половине
(2022-06..2024-06) и судится на второй; rule_b - наоборот. Иначе правило знало бы будущее окна суда.

    python -X utf8 scripts/t409_reach_rule.py --self-test
    python -X utf8 scripts/t409_reach_rule.py --plan
"""
# rank:ok - правило одно и не выбирается по деньгам; порог D_STAR назван до прогона
import argparse
import datetime as dt
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

D_STAR = 0.6
TP_FLOOR = 1
HALVES = {"a": ("2022-06-01", "2024-06-22"), "b": ("2024-06-22", "2026-07-15")}
LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")


def reach_of(symbol: str, d0: str, d1: str) -> dict:
    """{side: median 30-day favourable move in pips} of the tape's H1 bars inside [d0, d1)."""
    import numpy as np
    import pandas as pd
    from python_bridge import tick_cache
    bars = tick_cache.load_or_fetch_rates(symbol, "H1", dt.datetime.strptime(d0, "%Y-%m-%d"),
                                          dt.datetime.strptime(d1, "%Y-%m-%d"), require_cache=True)
    pip = float(tick_cache.load_pip_size(symbol))
    t = pd.to_datetime(bars["time"], unit="s")
    tmax = t.max()
    rev = (tmax - t).iloc[::-1]
    hi = pd.Series(bars["high"].values[::-1], index=pd.to_datetime(0) + rev.values)
    lo = pd.Series(bars["low"].values[::-1], index=pd.to_datetime(0) + rev.values)
    fmax = hi.rolling("720h").max().values[::-1]
    fmin = lo.rolling("720h").min().values[::-1]
    close = bars["close"].values
    keep = (t <= tmax - pd.Timedelta(hours=720)).values
    return {"buy": float(np.median((fmax - close)[keep] / pip)), "sell": float(np.median((close - fmin)[keep] / pip))}


def gaps(dist: list, lots: list) -> list:
    """Distance in pips from knee n to the lot-weighted breakeven of knees 1..n, n = 1..len."""
    out = []
    for n in range(1, len(dist) + 1):
        d, l = dist[:n], lots[:n]
        out.append(d[-1] - sum(x * w for x, w in zip(d, l)) / sum(l))
    return out


def tp_line(base: float, l1: int, c1: int, n: int) -> float:
    return base + c1 * (n + 1 - l1) if (l1 and n >= l1) else base


def fit_tiers(tp_now: list, caps: list, base: float, n_max: int) -> tuple:
    """(l1, c1) with an INTEGER correction so that the tier line never exceeds the cap on knees 1..n_max and never
    falls below TP_FLOOR; among the feasible, the one that cuts the least. None when no line fits."""
    best, best_cost = None, None
    for l1 in range(2, n_max + 1):
        for c1 in range(0, -60, -1):
            ok, cost = True, 0.0
            for n in range(1, n_max + 1):
                v = min(tp_line(base, l1, c1, n), tp_now[n - 1])
                if v > caps[n - 1] + 1e-9 or v < TP_FLOOR - 1e-9:
                    ok = False
                    break
                cost += tp_now[n - 1] - v
            if ok and (best_cost is None or cost < best_cost):
                best, best_cost = (l1, c1), cost
    return best


def rule_cfg(cfg: dict, symbol: str, reach: dict, n_max_of: dict) -> tuple:
    """(config with the rule, {side: description}) - the side is left alone when its target already respects
    the cap on every reachable knee."""
    import cut_ladder as CL
    import t379_resolution_sweep as T379
    from python_bridge import tick_cache
    from python_bridge.config import SupervisorConfig
    out, notes = dict(cfg), {}
    pip = float(tick_cache.load_pip_size(symbol))
    for side in ("buy", "sell"):
        n_max = int(n_max_of.get(side) or 0)
        if n_max < 2:
            notes[side] = "глубже одного колена не ходит"
            continue
        rows, _u = CL.static_ladder(SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg.items() if k != "symbol"}),
                                    side, symbol, n_max)
        dist = [r["dist_from_first"] / pip for r in rows]
        g = gaps(dist, [r["lot"] for r in rows])
        tp_now = [float(T379.tp_target(cfg, side, n)) for n in range(1, n_max + 1)]
        caps = [max(TP_FLOOR, D_STAR * reach[side] - g[n - 1]) for n in range(1, n_max + 1)]
        if all(tp_now[n] <= caps[n] + 1e-9 for n in range(n_max)):
            notes[side] = "цель уже под потолком D %.1f" % D_STAR
            continue
        base = float(cfg.get("take_proffit_base_pips_%s" % side) or 0)
        fit = fit_tiers(tp_now, caps, base, n_max)
        if fit is None:
            notes[side] = "линии под потолком нет: база цели выше потолка уже на мелких коленах"
            continue
        l1, c1 = fit
        out["take_proffit_level1_base_%s" % side] = l1
        out["take_proffit_level1_corr_base_%s" % side] = c1
        for k in ("take_proffit_level2_base_%s" % side, "take_proffit_level3_base_%s" % side):
            if out.get(k):
                out[k] = 0
        first = next(n for n in range(1, n_max + 1) if tp_now[n - 1] > caps[n - 1] + 1e-9)
        notes[side] = "цель режется с колена %d: ярус с %d, поправка %+d пипса на колено" % (first, l1, c1)
    return out, notes


def plan(symbols) -> list:
    import t351_partial_sweep as P
    from champions import champion_card
    from python_bridge.catalog import cardfile
    import t357_which_knees as K
    rows = []
    for sym in symbols:
        base = P.base_config(sym)
        card = cardfile.read_json(champion_card(sym))
        depth = {s: K.max_depth(card, s) for s in ("buy", "sell")}
        for half, (d0, d1) in HALVES.items():
            rc = reach_of(sym, d0, d1)
            cfg, notes = rule_cfg(base, sym, rc, depth)
            changed = sorted(k for k in cfg if cfg.get(k) != base.get(k))
            rows.append({"symbol": sym, "half": half, "reach": rc, "depth": depth, "notes": notes, "changed": changed})
    return rows


def self_test() -> int:
    assert gaps([0.0, 10.0, 20.0], [1.0, 1.0, 2.0])[2] == 7.5
    assert tp_line(10, 4, -2, 3) == 10 and tp_line(10, 4, -2, 5) == 6
    # a cap that falls with depth: the fit must stay under it everywhere and never go below the floor
    tp_now = [10.0] * 8
    caps = [20.0, 20.0, 15.0, 10.0, 8.0, 6.0, 4.0, 2.0]
    l1, c1 = fit_tiers(tp_now, caps, 10.0, 8)
    assert all(min(tp_line(10.0, l1, c1, n), 10.0) <= caps[n - 1] + 1e-9 for n in range(1, 9)), (l1, c1)
    assert all(min(tp_line(10.0, l1, c1, n), 10.0) >= TP_FLOOR for n in range(1, 9))
    assert fit_tiers([10.0, 10.0], [0.5, 0.5], 10.0, 2) is None     # the base itself is above the cap
    print("t409_reach_rule self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    for r in plan(LEGS):
        print("%s половина %s: досягаемость buy %.0f / sell %.0f, глубина %s" % (
            r["symbol"], r["half"], r["reach"]["buy"], r["reach"]["sell"], r["depth"]))
        for side, note in r["notes"].items():
            print("    %-4s %s" % (side, note))
        print("    поля: %s" % (", ".join(r["changed"]) or "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
