# -*- coding: utf-8 -*-
"""T-340 п.2: ГРАНИЦА ИЗ ГЕОМЕТРИИ ПРОТИВ ГРАНИЦЫ ИЗ ДЕНЕГ - КОНФИГ К КОНФИГУ НА ПУЛЕ T-274, БЕЗ ПРОГОНОВ.

Приёмка п.2: граница ВЫЧИСЛЯЕТСЯ, а не ищется перебором, формула названа, и её точность перемерена НА ЭТОМ
пуле. Грубая проверка на пяти чемпионах (28.09, заметка formula_rough_0928) сравнивала K одного конфига с
границей, сведённой по ста, - нечестно. Здесь каждый конфиг пула судится сам с собой.

  формула   K_D - первое колено n (2..15) лестницы конфига на его ОПТИМИЗИРОВАННОЙ стороне (пул BUY или SELL), где
            (нужный откат R(n) + цель выхода) / досягаемость стороны за 30 дней >= D_STAR (механизм T-409.1:
            фатальность растёт с D; досягаемость - по первой половине окна, t409_reach_rule.reach_of);
  деньги    d* - наименьшее колено K, при котором сумма прибыли корзин ЭТОЙ стороны глубиной не меньше K
            отрицательна (определение depth_boundary / переписи п.1); нет такого K - границы нет;
  точность  доля конфигов, где |K_D - d*| <= 1, и ранговая связь K_D с d* по ноге (Спирмен).

    python -X utf8 scripts/t340_formula_check.py --self-test
    python -X utf8 scripts/t340_formula_check.py
"""
# table:ok - проверка формулы по конфигам пула, рук и денежного вердикта нет
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
D_STAR = 0.6
KMAX = 15
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T340_formula_check.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T340_formula_check.json")


def d_star(cycles: list, direction: int, kmax: int = KMAX):
    """Smallest K whose tail (baskets of this side at depth >= K) sums to a loss; None when there is none."""
    by = {}
    for c in cycles:
        if int(c.get("direction") or 0) != direction:
            continue
        lv = int(c.get("levels") or 0)
        by[lv] = by.get(lv, 0.0) + float(c.get("profit") or 0.0)
    tail = 0.0
    tails = {}
    for k in range(kmax + 5, 0, -1):
        tail += by.get(k, 0.0)
        tails[k] = tail
    for k in range(2, kmax + 1):
        if tails.get(k, 0.0) < 0.0:
            return k
    return None


def k_formula(ds: list, d_star_level: float = D_STAR):
    """ds: [(n, D)] - the first knee whose D reaches the level; None when the ladder never does."""
    return next((n for n, d in ds if d >= d_star_level), None)


def ladder_d(cfg: dict, sym: str, side: str, reach: float) -> list:
    import t409_reach_rule as RR
    import t379_resolution_sweep as T379
    import cut_ladder as CL
    from python_bridge import tick_cache
    from python_bridge.config import SupervisorConfig
    pip = float(tick_cache.load_pip_size(sym))
    cap = int(cfg.get("max_open_orders_base_%s" % side) or KMAX)
    rows, _u = CL.static_ladder(SupervisorConfig(symbol=sym, **{k: v for k, v in cfg.items() if k != "symbol"}),
                                side, sym, cap)
    gs = RR.gaps([r["dist_from_first"] / pip for r in rows], [r["lot"] for r in rows])
    return [(n, (gs[n - 1] + float(T379.tp_target(cfg, side, n))) / reach) for n in range(2, len(gs) + 1)]


def spearman(xs: list, ys: list):
    import numpy as np
    from scipy.stats import spearmanr
    if len(xs) < 5 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    return float(spearmanr(np.asarray(xs), np.asarray(ys)).correlation)


def check() -> dict:
    import t409_reach_rule as RR
    import farm_repro_check as FR
    from python_bridge.catalog import cardfile
    res = {}
    for sym in LEGS:
        reach = RR.reach_of(sym, *RR.HALVES["a"])
        pts = []
        for d in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T274_POOL_*_%s_PAD0p30" % sym))):
            side = "buy" if "_BUY_" in os.path.basename(d) else "sell"
            direction = 1 if side == "buy" else -1
            for p in sorted(glob.glob(os.path.join(d, "*.json")) + glob.glob(os.path.join(d, "*.json.gz"))):
                if os.path.basename(p).startswith("_"):
                    continue
                card = cardfile.read_json(p)
                pl = card.get("payload") or ((card.get("test_runs") or [{}])[0])
                cyc = pl.get("cycles") if isinstance(pl.get("cycles"), list) else []
                if not cyc:
                    continue
                try:
                    cfg, _src = FR.resolve_config(card, p)
                    kd = k_formula(ladder_d(cfg, sym, side, reach[side]))
                except Exception as e:                      # noqa: BLE001 - a config the ladder cannot build is counted
                    print("[T-340] %s %s: лестница не строится - %s" % (sym, os.path.basename(p)[-20:], str(e)[:80]))
                    continue
                pts.append({"side": side, "k_d": kd, "d_star": d_star(cyc, direction)})
        both = [x for x in pts if x["k_d"] is not None and x["d_star"] is not None]
        hit = sum(1 for x in both if abs(x["k_d"] - x["d_star"]) <= 1)
        res[sym] = {"configs": len(pts), "both": len(both), "hit1": hit,
                    "no_boundary": sum(1 for x in pts if x["d_star"] is None),
                    "no_formula": sum(1 for x in pts if x["k_d"] is None),
                    "rho": spearman([x["k_d"] for x in both], [x["d_star"] for x in both]),
                    "median_gap": (sorted(x["k_d"] - x["d_star"] for x in both)[len(both) // 2] if both else None)}
        print("[T-340] %s: конфигов %d, у обоих границ %d, в пределах колена %d, rho %s" % (
            sym, len(pts), len(both), hit, res[sym]["rho"]), flush=True)
    return res


def render(res: dict) -> str:
    import provenance
    L = ["T-340 П.2: ГРАНИЦА ИЗ ГЕОМЕТРИИ ПРОТИВ ГРАНИЦЫ ИЗ ДЕНЕГ, КОНФИГ К КОНФИГУ НА ПУЛЕ T-274",
         provenance.stamp(profile="честный пул T-274 на платной ленте (пад 0.30), без прогонов",
                          units={"ног": len(LEGS), "порог D": D_STAR},
                          window="2022-06..2026-07; досягаемость - первая половина окна",
                          source="run_catalog/T274_POOL_<SIDE>_<SYM>_PAD0p30"), "",
         "K_D - первое колено, где (нужный откат + цель) / месячная досягаемость стороны >= %.1f; d* - первое колено," % D_STAR,
         "с которого сумма корзин этой стороны глубже него в минусе. Попадание - |K_D - d*| не больше одного колена.", "",
         "  %-7s %8s %9s %11s %8s %9s %10s %9s" % ("нога", "конфигов", "обе есть", "в колено", "доля", "rho",
                                                   "K_D - d*", "без d*")]
    th = tb = 0
    for sym in LEGS:
        r = res[sym]
        th += r["hit1"]
        tb += r["both"]
        L.append("  %-7s %8d %9d %11d %7.0f%% %9s %10s %9d" % (
            sym, r["configs"], r["both"], r["hit1"], 100.0 * r["hit1"] / r["both"] if r["both"] else 0.0,
            "-" if r["rho"] is None else "%+.2f" % r["rho"], "-" if r["median_gap"] is None else "%+d" % r["median_gap"],
            r["no_boundary"]))
    L += ["", "ВСЕГО: в пределах одного колена %d из %d конфигов (%.0f%%)" % (th, tb, 100.0 * th / tb if tb else 0.0)]
    return "\n".join(L) + "\n"


def self_test() -> int:
    cyc = [{"direction": 1, "levels": 1, "profit": 10.0}, {"direction": 1, "levels": 5, "profit": -3.0},
           {"direction": 1, "levels": 7, "profit": -20.0}, {"direction": -1, "levels": 9, "profit": -50.0}]
    # buy tail: K=2..5 -> -23 (<0) - the first negative tail is at K=2 since levels 5 and 7 lose
    assert d_star(cyc, 1) == 2, d_star(cyc, 1)
    cyc2 = [{"direction": 1, "levels": 2, "profit": 5.0}, {"direction": 1, "levels": 3, "profit": 50.0},
            {"direction": 1, "levels": 5, "profit": -10.0}, {"direction": 1, "levels": 8, "profit": -30.0}]
    assert d_star(cyc2, 1) == 4, d_star(cyc2, 1)          # tails: K=2 +15, K=3 +10, K=4 -40
    assert d_star(cyc2, -1) is None
    assert k_formula([(2, 0.1), (3, 0.59), (4, 0.6), (5, 0.9)]) == 4 and k_formula([(2, 0.1)]) is None
    print("t340_formula_check self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = check()
    text = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
