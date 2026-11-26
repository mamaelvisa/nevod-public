# -*- coding: utf-8 -*-
"""Is an A/B arm's advantage a MECHANISM or a single quarter?

WHY THIS EXISTS. `scripts/config_ab.py` reports an arm by the SUM of its
per-quarter deltas, and the sum is exactly the estimator this project has
already ruled inconsistent for its own data: the excursion tail of gold has
alpha ~1.35 (docs/FINDINGS.md), so at alpha < 2 the variance does not exist,
the sample mean does not converge, and a sum over 16-18 quarters is one draw
of the tail rather than an estimate of anything.

The same file names the estimators that ARE legitimate under such a tail -
FREQUENCIES (Bernoulli, finite variance, exact intervals) and QUANTILES
(consistent for any distribution with a density) - and the filter economics of
16.08 added a third discipline: a value that collapses when its single best
BLOCK is removed is one observation, not a rule, however many events fell into
it. There the block was a calendar day; here every quarter is its own backtest
over its own window, so the quarter is the honest block and the arms are PAIRED
within it.

WHAT IS COMPUTED, per arm, against the base arm of the same file:

    delta_q      net_profit_liquidation(arm, q) - net_profit_liquidation(base, q)
    acted        quarters where delta_q != 0 - i.e. where the lever DID anything
    sign test    exact two-sided binomial on the acted quarters, p = 0.5
    median       median delta over acted quarters
    leave-one-out    sum with the single best quarter removed
    top share    best quarter's delta as a share of the sum
    hangs        quarters carrying a hanging basket, base vs arm

VERDICTS, and they can come out negative:

    ОДИН КВАРТАЛ      the best quarter carries >= 50% of the sum
    СУММА ПЕРЕВОРА-   removing the best quarter flips the sign, i.e. the whole
    ЧИВАЕТСЯ          claim rests on one window

The hang column is reported apart on purpose. An arm may act uniformly on the
EVENT it targets and still owe its money to one draw - those are two different
claims, and merging them is how "works, and largely" gets written down.

    python -X utf8 scripts/ab_stability.py --self-test
    python -X utf8 scripts/ab_stability.py run_catalog/T022_AB_AUDUSD_v2 \
                                           run_catalog/T022_AB_GBPUSD_v2
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

METRIC = "net_profit_liquidation"
TOP_SHARE_WARN = 0.50


def binom_two_sided(k: int, n: int) -> float:
    """Exact two-sided binomial p at p0 = 0.5, by the symmetric tail rule.

    No scipy: the distribution is symmetric at p0 = 0.5, so the two-sided p is
    twice the tail beyond the more extreme of k and n - k, capped at 1.
    """
    if n <= 0:
        return 1.0
    m = max(k, n - k)
    tail = sum(math.comb(n, i) for i in range(m, n + 1)) / (2.0 ** n)
    return min(1.0, 2.0 * tail)


def load(path: str) -> tuple[str, list]:
    """(name, rows) from a config_ab runs.json, given the file or its dir."""
    if os.path.isdir(path):
        path = os.path.join(path, "runs.json")
    with open(path, encoding="utf-8") as fh:
        rows = json.load(fh)
    if not isinstance(rows, list) or not rows:
        raise SystemExit(f"{path}: ожидаю непустой список прогонов")
    return os.path.basename(os.path.dirname(os.path.abspath(path))), rows


def judge(rows: list, base_arm: str = "base") -> dict:
    by = {}
    for r in rows:
        by[(r.get("arm"), tuple(r.get("window") or ()))] = r
    arms = [a for a in dict.fromkeys(r.get("arm") for r in rows) if a != base_arm]
    windows = sorted({tuple(r.get("window") or ()) for r in rows})
    if not any(k[0] == base_arm for k in by):
        raise SystemExit(f"в файле нет плеча {base_arm!r}")

    def hang_quarters(arm):
        return sum(1 for w in windows
                   if by.get((arm, w)) and float(by[(arm, w)].get("hang") or 0.0) != 0.0)

    out = {"windows": len(windows), "arms": [],
           "base_sum": sum(float(by[(base_arm, w)][METRIC]) for w in windows
                           if (base_arm, w) in by),
           "base_hangs": hang_quarters(base_arm)}
    for arm in arms:
        pairs = [(w, float(by[(arm, w)][METRIC]) - float(by[(base_arm, w)][METRIC]))
                 for w in windows if (arm, w) in by and (base_arm, w) in by]
        d = [v for _, v in pairs]
        total = sum(d)
        acted = [v for v in d if v != 0.0]
        pos = sum(1 for v in acted if v > 0)
        best_i = max(range(len(d)), key=lambda i: d[i]) if d else 0
        loo = total - d[best_i] if d else 0.0
        # Share of the sum carried by the best quarter. Above 1.0 means the rest
        # of the sample is NEGATIVE and the claim is that one window.
        share = (d[best_i] / total) if total else float("nan")
        verdict = "устойчиво"
        if not acted:
            verdict = "НЕ ДЕЙСТВОВАЛО"
        elif total <= 0:
            verdict = "СУММА НЕ ПОЛОЖИТЕЛЬНА"
        elif loo * total <= 0:
            verdict = "СУММА ПЕРЕВОРАЧИВАЕТСЯ БЕЗ ОДНОГО КВАРТАЛА"
        elif share >= TOP_SHARE_WARN:
            verdict = "ОДИН КВАРТАЛ"
        out["arms"].append({
            "arm": arm, "sum": total, "n": len(d), "acted": len(acted),
            "pos": pos, "neg": len(acted) - pos,
            "p_sign": binom_two_sided(pos, len(acted)),
            "median": st.median(acted) if acted else 0.0,
            "median_all": st.median(d) if d else 0.0,
            "worst": min(d) if d else 0.0,
            "best_window": pairs[best_i][0][0] if pairs else "-",
            "best": d[best_i] if d else 0.0,
            "loo": loo, "top_share": share,
            "hangs": hang_quarters(arm), "verdict": verdict,
        })
    return out


def render(name: str, res: dict) -> str:
    out = []
    A = out.append
    A("=" * 78)
    A(f"{name}: кварталов {res['windows']}, база {res['base_sum']:,.0f}, "
      f"кварталов с висяком у базы {res['base_hangs']}")
    A(f"  {'плечо':<10}{'сумма':>10}{'действ.':>9}{'+/-':>8}{'p знака':>9}"
      f"{'медиана':>10}{'без лучшего':>13}{'доля':>7}{'висяк':>7}")
    for a in res["arms"]:
        A(f"  {a['arm']:<10}{a['sum']:>10,.0f}{a['acted']:>6}/{a['n']:<2}"
          f"{a['pos']:>5}/{a['neg']:<2}{a['p_sign']:>9.3f}"
          f"{a['median']:>10,.0f}{a['loo']:>13,.0f}"
          f"{100 * a['top_share']:>6.0f}%{a['hangs']:>7}")
    A("")
    for a in res["arms"]:
        A(f"  {a['arm']:<10} {a['verdict']}"
          f"   (лучший квартал {a['best_window']} даёт {a['best']:,.0f}, "
          f"худший {a['worst']:,.0f})")
    return "\n".join(out)


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  {'OK ' if cond else 'СБОЙ'} {name}{'  - ' + detail if detail else ''}")

    check("двусторонний биномиальный: 8 из 16 - это единица",
          abs(binom_two_sided(8, 16) - 1.0) < 1e-12, f"{binom_two_sided(8, 16):.6f}")
    check("двусторонний биномиальный: 16 из 16",
          abs(binom_two_sided(16, 16) - 2.0 / 65536) < 1e-12,
          f"{binom_two_sided(16, 16):.8f}")
    check("двусторонний биномиальный симметричен",
          abs(binom_two_sided(3, 16) - binom_two_sided(13, 16)) < 1e-15)

    def rows(deltas, hangs_base=None, hangs_arm=None, arm="k"):
        hb = hangs_base or [0.0] * len(deltas)
        ha = hangs_arm or [0.0] * len(deltas)
        r = []
        for i, dv in enumerate(deltas):
            w = [f"20{22 + i // 4}-{1 + 3 * (i % 4):02d}-01", "x"]
            r.append({"arm": "base", "window": w, METRIC: 100.0, "hang": hb[i]})
            r.append({"arm": arm, "window": w, METRIC: 100.0 + dv, "hang": ha[i]})
        return r

    # Uniform improvement: every quarter helps by the same amount. Nothing here
    # is a tail draw, so the instrument must NOT flag it.
    r = judge(rows([50.0] * 16))["arms"][0]
    check("равномерное улучшение признано устойчивым", r["verdict"] == "устойчиво",
          r["verdict"])
    check("  и знаковый тест это видит", r["p_sign"] < 0.001, f"p={r['p_sign']:.5f}")
    check("  и доля лучшего квартала мала", r["top_share"] < 0.1,
          f"{100 * r['top_share']:.1f}%")

    # One quarter carries everything and the rest is negative: the sum is
    # positive, and it must NOT be called a mechanism.
    d = [-20.0] * 15 + [800.0]
    r = judge(rows(d))["arms"][0]
    check("сумма положительна", r["sum"] > 0, f"{r['sum']:,.0f}")
    check("но признана переворачивающейся",
          r["verdict"] == "СУММА ПЕРЕВОРАЧИВАЕТСЯ БЕЗ ОДНОГО КВАРТАЛА", r["verdict"])
    check("  без лучшего квартала знак минус", r["loo"] < 0, f"{r['loo']:,.0f}")
    check("  медиана отрицательна", r["median"] < 0, f"{r['median']:,.0f}")

    # Best quarter above half but the rest still positive: milder verdict.
    d = [10.0] * 15 + [400.0]
    r = judge(rows(d))["arms"][0]
    check("больше половины в одном квартале - метка ОДИН КВАРТАЛ",
          r["verdict"] == "ОДИН КВАРТАЛ",
          f"{r['verdict']} при доле {100 * r['top_share']:.0f}%")

    # Ties are quarters where the lever did nothing: they must not be counted
    # as evidence either way, and the report must say how often it acted.
    d = [0.0] * 10 + [30.0] * 6
    r = judge(rows(d))["arms"][0]
    check("бездействие не идёт в знаковый тест", r["acted"] == 6 and r["n"] == 16,
          f"действовало {r['acted']} из {r['n']}")

    # A losing arm must be named as such rather than dressed up.
    r = judge(rows([-30.0] * 16))["arms"][0]
    check("убыточное плечо названо убыточным",
          r["verdict"] == "СУММА НЕ ПОЛОЖИТЕЛЬНА", r["verdict"])

    # Hang counting is the structural claim and is read from its own field.
    r = judge(rows([5.0] * 16, hangs_base=[-1.0] * 12 + [0.0] * 4,
                   hangs_arm=[0.0] * 16))
    check("висяки базы посчитаны", r["base_hangs"] == 12, str(r["base_hangs"]))
    check("висяки плеча посчитаны", r["arms"][0]["hangs"] == 0,
          str(r["arms"][0]["hangs"]))

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="*", help="каталоги или runs.json от config_ab")
    ap.add_argument("--base", default="base", help="имя базового плеча")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.paths:
        ap.error("нужен хотя бы один каталог A/B (или --self-test)")
    print("УСТОЙЧИВОСТЬ ПЛЕЧА A/B: механизм или один квартал")
    print("Сумма при alpha ~1.35 не оценка, а один розыгрыш хвоста, поэтому")
    print("судим знаком, медианой и снятием лучшего квартала. Колонка висяков")
    print("стоит отдельно: плечо может действовать равномерно на СОБЫТИЕ и")
    print("при этом быть обязано деньгами одному окну.")
    for p in a.paths:
        name, rows = load(p)
        print()
        print(render(name, judge(rows, a.base)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
