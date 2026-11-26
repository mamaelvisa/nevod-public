#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-156: block bootstrap of the CAPITAL FLOOR - a distribution, not one path.

WHY. Every wf_floor_oos report ends with the same confession (the T38
caveat): the floor is |worst floating| of ONE realized path. "Floor 3421"
is a sample of size one from a tail distribution. This instrument turns it
into "q95 of the floor is N" by resampling the realized OOS legs.

ZERO RUNS. The input is what wf_floor_oos already wrote:
run_catalog/WF_FLOOR_OOS_*/legs.json - per-leg worst_floating, margin_peak
and net_profit_liquidation. Nothing is re-simulated.

METHOD. Block = one OOS fold window (a quarter here), carrying ALL its
legs together, exactly as the per-fold row of the wf_floor_oos report.
B paths of H blocks each (H = 4 quarters = one year) are drawn WITH
REPLACEMENT; the floor of a path is computed by wf_floor_oos.floor_block
- imported, not re-typed, so the arithmetic cannot drift from the report
it is supposed to extend.

    python -X utf8 scripts/t156_bootstrap_floor.py --self-test
    python -X utf8 scripts/t156_bootstrap_floor.py \
        --catalog run_catalog/WF_FLOOR_OOS_T40A_EURCAD

WHAT IT CANNOT DO, printed with every result: quarter-sized blocks cut
inter-quarter dependence, and resampling observed blocks can never produce
a floor deeper than the deepest observed block. Both push the same way -
this is a LOWER bound on the tail.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from wf_floor_oos import floor_block            # noqa: E402  the ONE formula

#: horizon of the money bar: a year assembled from quarterly blocks.
DEFAULT_HORIZON = 4
DEFAULT_PATHS = 2000
DEFAULT_DEPOSIT = 10_000.0
QUANTILES = (0.50, 0.90, 0.95, 0.99)

#: A bootstrap over a single block is a point mass wearing a distribution's
#: clothes. Fewer blocks than this is a refusal, not a warning.
MIN_BLOCKS = 2


def load_legs(catalog: str) -> list:
    """Usable leg rows of one wf_floor_oos catalog (legs.json)."""
    path = catalog if catalog.endswith(".json") else os.path.join(
        catalog, "legs.json")
    path = path if os.path.isabs(path) else os.path.join(ROOT, path)
    rows = cardfile.read_json(path)
    ok = [r for r in rows
          if not r.get("error") and r.get("worst_floating") is not None]
    return ok


def build_blocks(rows: list) -> list:
    """[{fold, window, legs, floor, ...}] - one block per OOS fold window.

    A block keeps ALL legs of its fold together: that is the unit that was
    actually observed, and it reproduces the per-fold row of the
    wf_floor_oos report line for line.
    """
    out = []
    for fold in sorted({r["fold"] for r in rows}):
        legs = [r for r in rows if r["fold"] == fold]
        b = floor_block(legs)
        if b is None:
            continue
        s, fmin, margin, floor, per, _est = b
        out.append({"fold": fold, "window": list(legs[0].get("window") or []),
                    "legs": legs, "n_legs": len(legs), "net_liq": s,
                    "worst_floating": fmin, "margin_peak": margin,
                    "floor": floor, "income_per_floor": per})
    return out


def empirical_quantile(sorted_vals: np.ndarray, q: float) -> float:
    """Inverse-CDF quantile: smallest value with empirical CDF >= q.

    Written out rather than delegated so the self-test can reproduce it by
    hand: index = ceil(q * B) - 1 over the ascending sample.
    """
    n = len(sorted_vals)
    idx = min(max(int(math.ceil(q * n)) - 1, 0), n - 1)
    return float(sorted_vals[idx])


def bootstrap(blocks: list, *, paths: int = DEFAULT_PATHS,
              horizon: int = DEFAULT_HORIZON, seed: int = 12345) -> dict:
    """B resampled paths of `horizon` blocks, floor of each by floor_block."""
    if len(blocks) < MIN_BLOCKS:
        raise ValueError(
            f"t156: недобор ног - блоков {len(blocks)}, нужно минимум "
            f"{MIN_BLOCKS}; бутстреп по одному блоку это точечная масса, "
            f"а не распределение")
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(blocks), size=(paths, horizon))
    floors = np.empty(paths, dtype=np.float64)
    incomes = np.empty(paths, dtype=np.float64)
    for i in range(paths):
        rs = []
        for j in draws[i]:
            rs.extend(blocks[j]["legs"])
        s, _fmin, _mg, floor, _per, _est = floor_block(rs)
        floors[i] = floor
        incomes[i] = s
    return {"floors": floors, "incomes": incomes, "draws": draws,
            "paths": paths, "horizon": horizon, "seed": seed,
            "n_blocks": len(blocks)}


def summarize(res: dict, deposit: float) -> dict:
    """Quantiles of the floor, P(floor > deposit), income per floor dollar."""
    fl = np.sort(res["floors"])
    inc = res["incomes"]
    per = np.sort(inc / res["floors"])
    return {
        "quantiles": {q: empirical_quantile(fl, q) for q in QUANTILES},
        "p_floor_gt_deposit": float(np.mean(res["floors"] > deposit)),
        "deposit": float(deposit),
        "floor_min": float(fl[0]), "floor_max": float(fl[-1]),
        "floor_mean": float(fl.mean()),
        # share of paths pinned to the deepest observed block - the
        # saturation that makes the upper quantiles stop moving
        "share_at_ceiling": float(np.mean(res["floors"] >= fl[-1] - 1e-9)),
        "income_median": float(np.median(inc)),
        "income_per_floor_median": empirical_quantile(per, 0.50),
        "income_per_floor_q10": empirical_quantile(per, 0.10),
    }


def render(name: str, blocks: list, res: dict, summ: dict,
           realized) -> str:
    """The full report, ASCII-only around every digit (CLAUDE.md rule)."""
    L = []
    A = L.append
    A("")
    A(f"T-156 БУТСТРЕП-ПОЛ: {name}")
    A(f"блоков (ног-окон) {len(blocks)}, путей {res['paths']}, "
      f"горизонт {res['horizon']} блока, seed {res['seed']}, прогонов 0")
    A("")
    A("БЛОКИ (совпадают с пофолдовыми строками отчёта wf_floor_oos):")
    A("блок     окно                     ног      net_liq   худш.плав.  "
      "пик маржи        ПОЛ")
    for b in blocks:
        w = f"{b['window'][0]}..{b['window'][1]}" if len(b["window"]) == 2 \
            else "(окно не указано)"
        A(f"{b['fold']:8s} {w:<22} {b['n_legs']:>5} {b['net_liq']:>12,.0f} "
          f"{b['worst_floating']:>12,.0f} {b['margin_peak']:>10,.0f} "
          f"{b['floor']:>10,.0f}")
    A("")
    A(f"РАСПРЕДЕЛЕНИЕ ПОЛА ЗА ГОД (B = {res['paths']} путей по "
      f"{res['horizon']} квартала, выборка блоков С ВОЗВРАТОМ):")
    for q in QUANTILES:
        A(f"  q{int(q * 100):<3d} пола   {summ['quantiles'][q]:>12,.0f}")
    A(f"  минимум      {summ['floor_min']:>12,.0f}")
    A(f"  максимум     {summ['floor_max']:>12,.0f}")
    A(f"  среднее      {summ['floor_mean']:>12,.0f}")
    A("")
    A(f"P(пол > депозита {summ['deposit']:,.0f}) = "
      f"{summ['p_floor_gt_deposit'] * 100:.2f} процента "
      f"({int(round(summ['p_floor_gt_deposit'] * res['paths']))} путей "
      f"из {res['paths']})")
    A("")
    A("ДОХОД ЗА ТОТ ЖЕ ГОД (справочно, та же пересборка):")
    A(f"  медиана net_liq                {summ['income_median']:>12,.0f}")
    A(f"  медиана дохода на доллар пола  "
      f"{summ['income_per_floor_median']:>12.2f}")
    A(f"  q10 дохода на доллар пола      "
      f"{summ['income_per_floor_q10']:>12.2f}")
    if realized is not None:
        A("")
        A(f"ДЛЯ СРАВНЕНИЯ, ОДИН РЕАЛИЗОВАННЫЙ ПУТЬ (все {len(blocks)} "
          f"блоков подряд, как в wf_floor_oos): пол {realized:,.0f}")
    A("")
    A("ОГОВОРКА, ЧИТАТЬ ВМЕСТЕ С ЧИСЛАМИ (обе части тянут в одну сторону,")
    A("поэтому это оценка СНИЗУ для хвоста, а не гарантия):")
    A("  1. Блоки размером в ногу РВУТ МЕЖКВАРТАЛЬНУЮ ЗАВИСИМОСТЬ. Реальный")
    A("     плохой год - это плохие кварталы подряд, одной причиной; здесь")
    A("     кварталы склеены независимо, и связная серия воспроизводится")
    A("     только случайно. Хвост от этого беднее настоящего.")
    A("  2. Пересборка НАБЛЮДЁННЫХ блоков не может дать пол глубже самого")
    A("     глубокого наблюдённого блока: максимум распределения выше")
    A(f"     ({summ['floor_max']:,.0f}) - это и есть худший блок выборки.")
    A("     Бутстреп перераспределяет уже увиденное, он не экстраполирует.")
    A(f"     На этом потолке сидит {summ['share_at_ceiling'] * 100:.1f} "
      f"процента путей: верхние квантили")
    A("     упираются в него и перестают двигаться, так что q95 и q99")
    A("     здесь читаются как ОДНА величина.")
    A("  3. Оговорка Т38 в силе внутри каждого блока: худшая плавающая")
    A("     блока сама взята с ОДНОГО пройденного пути.")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# self-test: two known legs, quantiles reproduced by hand
# ---------------------------------------------------------------------------

def _fake_leg(fold, fmin, margin, net_liq):
    return {"fold": fold, "run_id": fold + "_r", "window": ["2024-01-01",
            "2024-04-01"], "net_profit_liquidation": net_liq,
            "worst_floating": fmin, "margin_peak": margin, "error": None}


def self_test() -> int:
    """Two known blocks, hand arithmetic, plus the недобор refusal."""
    fails = []

    def check(label, got, want, tol=1e-9):
        ok = abs(float(got) - float(want)) <= tol
        print(f"  [{'ok ' if ok else 'FAIL'}] {label}: получено {got}, "
              f"руками {want}")
        if not ok:
            fails.append(label)

    # Hand arithmetic, so50: floor = (|fmin| + 0.5 * margin_peak) x 1.25
    #   block A: (2000 + 0.5*400) x 1.25 = 2750.0
    #   block B: (1000 + 0.5*100) x 1.25 = 1312.5
    # Over a MIXED path min(fmin) = -2000 and max(margin) = 400, so any path
    # holding at least one A has floor 2750.0 exactly. Hence a two-point
    # distribution: 1312.5 only when all 4 draws are B.
    #   P(floor = 1312.5) = (1/2)^4 = 1/16 = 0.0625
    #   P(floor = 2750.0) = 15/16 = 0.9375
    # Inverse-CDF quantiles: 1312.5 for q <= 0.0625, else 2750.0.
    blocks = build_blocks([_fake_leg("foldA", -2000.0, 400.0, 1000.0),
                           _fake_leg("foldB", -1000.0, 100.0, 500.0)])
    print("самопроверка на двух известных ногах:")
    if len(blocks) != 2:
        print("  [FAIL] блоков собрано не 2")
        return 1
    by = {b["fold"]: b for b in blocks}
    check("пол блока A", by["foldA"]["floor"], 2750.0)
    check("пол блока B", by["foldB"]["floor"], 1312.5)

    res = bootstrap(blocks, paths=2000, horizon=4, seed=20260825)
    summ = summarize(res, deposit=2000.0)
    for q, want in ((0.01, 1312.5), (0.50, 2750.0), (0.90, 2750.0),
                    (0.95, 2750.0), (0.99, 2750.0)):
        fl = np.sort(res["floors"])
        check(f"q{int(q * 100)} пола", empirical_quantile(fl, q), want)

    share_b = float(np.mean(res["floors"] == 1312.5))
    ok = abs(share_b - 0.0625) <= 0.02
    print(f"  [{'ok ' if ok else 'FAIL'}] доля путей из одних B: "
          f"{share_b:.4f}, руками 1/16 = 0.0625 (допуск 0.02)")
    if not ok:
        fails.append("доля 1/16")
    # deposit 2000 splits the two mass points: P = P(floor = 2750) = 15/16
    ok = abs(summ["p_floor_gt_deposit"] - (1.0 - share_b)) <= 1e-12
    print(f"  [{'ok ' if ok else 'FAIL'}] P(пол > 2000) = "
          f"{summ['p_floor_gt_deposit']:.4f}, руками 1 - доля B = "
          f"{1.0 - share_b:.4f}")
    if not ok:
        fails.append("P(пол > депозита)")

    # недобор ног = отказ
    try:
        bootstrap(build_blocks([_fake_leg("foldA", -2000.0, 400.0, 1000.0)]))
        print("  [FAIL] недобор ног (1 блок) НЕ вызвал отказа")
        fails.append("отказ на недоборе")
    except ValueError as e:
        print(f"  [ok ] недобор ног отвергнут: {e}")

    print("" if not fails else "")
    print(f"самопроверка: {'ПРОЙДЕНА' if not fails else 'ПРОВАЛЕНА -> ' + ', '.join(fails)}")
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--catalog", help="каталог wf_floor_oos с legs.json")
    ap.add_argument("--paths", type=int, default=DEFAULT_PATHS)
    ap.add_argument("--horizon", type=int, default=DEFAULT_HORIZON,
                    help="блоков в пути (4 квартала = год)")
    ap.add_argument("--deposit", type=float, default=DEFAULT_DEPOSIT)
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--out", default=None, help="куда положить report.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if not a.catalog:
        ap.error("нужен --catalog или --self-test")

    rows = load_legs(a.catalog)
    blocks = build_blocks(rows)
    res = bootstrap(blocks, paths=a.paths, horizon=a.horizon, seed=a.seed)
    summ = summarize(res, a.deposit)
    whole = floor_block(rows)
    text = render(os.path.basename(a.catalog.rstrip("/\\")), blocks, res,
                  summ, whole[3] if whole else None)
    print(text, flush=True)
    if a.out:
        out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(f"[written] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
