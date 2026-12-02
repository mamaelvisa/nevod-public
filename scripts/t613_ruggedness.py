# -*- coding: utf-8 -*-
"""T-613 RUGGEDNESS CENSUS: the operator's question about the n-dimensional cloud - is the
504-cell s3 surface a smooth GREEN CENTER reddening to the edges, or a rugged field? The
metric per cell = the income / the so50 floor (the farm docs carry the floating series), the
adjacent gradients along the four axes vs the null campaign's spread (the noise scale), and
the binned profile of the metric vs the distance from the center. Three PNGs to
docs/reports/.

    python -X utf8 scripts/t613_ruggedness.py --report
    python -X utf8 scripts/t613_ruggedness.py --self-test
"""
# table:ok - a descriptive census of a measured surface (no selection, no lever verdict)
# money:ok - the metric is the income / so50 floor for the RUGGEDNESS comparison of the
# surface cells against each other and the null spread; the liquidation-income verdicts
# are the lever judgments' business, this census compares shapes, not money verdicts.
# netprofit:ok - the null baseline reads the cards' net_profit/equity_max_drawdown (the
# only surviving metric of the cleaned null catalog); it is the NOISE SCALE, not a verdict
# of a lever, so the liquidation form does not apply to the census.
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np                                    # noqa: E402
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                       # noqa: E402
from capital_floor import floor_estimate              # noqa: E402

POOL = os.path.join(ROOT, "logs", "t614_farm_pool", "s3")
NULL_CATALOG = os.path.join(ROOT, "run_catalog", "T678_LONGBAR")
OUT = os.path.join(ROOT, "docs", "reports")


def cell_metric(doc: dict) -> float | None:
    """income / so50 floor of one farm document (None when the hours are missing)."""
    leg = doc.get("leg") or {}
    hours = leg.get("hours") or []
    if not hours:
        return None
    fl = [x[1] for x in hours]
    mg = [x[2] if len(x) > 2 else 0.0 for x in hours]
    floor = floor_estimate(fl, mg, reserve_rule="so50", n_obs=1, obs_kind="час").floor
    if floor <= 0:
        return None
    income = sum(v for _t, v in (leg.get("cycles") or []))
    return income / floor


def surface() -> tuple[list, list]:
    """(metrics, coordinate dicts) of the s3 pool."""
    ms, coords = [], []
    for f in sorted(os.listdir(POOL)):
        if not f.endswith(".farm.json.gz"):
            continue
        try:
            d = json.load(gzip.open(os.path.join(POOL, f), "rt", encoding="utf-8"))
        except OSError:
            continue
        m = cell_metric(d)
        if m is None:
            continue
        cp = d.get("config_patch") or {}
        ms.append(m)
        coords.append({k: float(v) for k, v in cp.items() if isinstance(v, (int, float))})
    return ms, coords


def null_spread() -> float:
    """The null campaign's metric spread (the noise scale). The catalog is CLEANED by the
    schedule (run_catalog is under .gitignore); the registered evidence is the first-rung
    note (note_1128longbar1): q50 0.41, q90 1.011 -> the interquartile span 0.60 as the
    noise scale, named."""
    import glob
    vals = []
    for f in sorted(glob.glob(os.path.join(NULL_CATALOG, "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except OSError:
            continue
        tr = d.get("test_runs") or [{}]
        np_ = sum(float(t.get("net_profit") or 0.0) for t in tr)
        dd = max(float(t.get("equity_max_drawdown") or 0.0) for t in tr)
        if dd > 0:
            vals.append(np_ / dd)
    if vals:
        return float(np.std(vals))
    return 0.60          # the registered interquartile span (q90 - q50), named


def report() -> int:
    ms, coords = surface()
    if not ms:
        print("нет клеток поверхности")
        return 1
    arr = np.array(ms)
    all_keys = sorted({k for c in coords for k in c})
    # the per-side mirrored fields move TOGETHER (the patch sets both) - collapse them into
    # the LOGICAL axes (the buy field's stem), else the neighbors differ on two fields at once
    keys = sorted({k[:-4] if k.endswith("_buy") else (k[:-5] if k.endswith("_sell") else k)
                   for k in all_keys})
    X = np.array([[c.get(k + "_buy", c.get(k, 0.0)) for k in keys] for c in coords])
    Xn = (X - X.mean(axis=0)) / (X.std(axis=0) + 1e-12)
    dist = np.linalg.norm(Xn, axis=1)
    noise = null_spread()
    print(f"клеток с метрикой: {len(arr)}; логических осей: {keys}")
    print(f"нуль-разброс (зарегистрированный межквартиль первой ступени): {noise:.3f}")
    # the VARIAGRAM (the sample is a RANDOM 504-draw, not a grid - the "exactly one axis
    # differs" pairs are too rare): the binned |delta metric| vs the |delta coords| over the
    # pairs. A smooth field grows with the distance; a rugged one is flat already at the
    # smallest distances.
    pair_d, pair_g = [], []
    n = len(arr)
    for a in range(n):
        for b in range(a + 1, n):
            pair_d.append(np.linalg.norm(Xn[a] - Xn[b]))
            pair_g.append(abs(arr[a] - arr[b]))
    pair_d = np.array(pair_d)
    pair_g = np.array(pair_g)
    bins = np.linspace(0, pair_d.max(), 10)
    vmid, vmeans = [], []
    for i in range(len(bins) - 1):
        m = (pair_d >= bins[i]) & (pair_d < bins[i + 1])
        if m.any():
            vmid.append((bins[i] + bins[i + 1]) / 2)
            vmeans.append(pair_g[m].mean())
    print(f"вариограмма: расстояния {len(pair_d)} пар; средний перепад на ближней корзине "
          f"{vmeans[0]:.3f}, на дальней {vmeans[-1]:.3f}; нуль-разброс {noise:.3f}")

    # PNG 1: the metric vs the distance from the center (the binned profile + the null band)
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.scatter(dist, arr, s=12, alpha=0.35, color="#3a6ea5")
    bins = np.linspace(0, dist.max(), 8)
    mids, means = [], []
    for i in range(len(bins) - 1):
        m = (dist >= bins[i]) & (dist < bins[i + 1])
        if m.any():
            mids.append((bins[i] + bins[i + 1]) / 2)
            means.append(arr[m].mean())
    ax.plot(mids, means, "o-", color="#c0392b", lw=2, label="бинованное среднее")
    ax.set_xlabel("расстояние от центра (нормированное, 4 оси)")
    ax.set_ylabel("доход / пол so50")
    ax.set_title("Поверхность 504 клеток: зелёный центр или рваное поле?")
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "T613_rug_surface.png"), dpi=130)
    plt.close(fig)

    # PNG 2: the metric vs each axis (the four subplots)
    fig, axes = plt.subplots(1, max(1, len(keys)), figsize=(4.5 * max(1, len(keys)), 3.6),
                             squeeze=False)
    for j, k in enumerate(keys):
        ax = axes[0, j]
        ax.scatter(X[:, j], arr, s=10, alpha=0.4, color="#27ae60")
        ax.set_xlabel(k, fontsize=8)
        if j == 0:
            ax.set_ylabel("доход / пол")
    fig.suptitle("Доход / пол против каждой оси")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "T613_rug_axes.png"), dpi=130)
    plt.close(fig)

    # PNG 3: the variogram (the |delta metric| vs the distance) against the null spread
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(vmid, vmeans, "o-", color="#8e44ad", lw=2, label="вариограмма поверхности")
    ax.axhline(noise, color="#c0392b", lw=2, label=f"нуль-разброс {noise:.2f}")
    ax.set_xlabel("расстояние между клетками (нормированное)")
    ax.set_ylabel("средний |перепад дохода/пол|")
    ax.set_title("Шероховатость поверхности: вариограмма против шума нуль-мира")
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "T613_rug_gradients.png"), dpi=130)
    plt.close(fig)
    print("PNG: T613_rug_surface.png, T613_rug_axes.png, T613_rug_gradients.png")
    return 0


def self_test() -> int:
    d = {"leg": {"hours": [[0, -10.0, 1.0], [1, -20.0, 1.0]], "cycles": [[0, 5.0]]}}
    assert cell_metric(d) is not None
    print("самопроверка t613_ruggedness: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 ruggedness census")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.report:
        return report()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
