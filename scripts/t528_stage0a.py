# -*- coding: utf-8 -*-
"""T-528 STAGE 0a: IS THE MAXIMIN RULE OF T-526.3 ROBUST - ONE PAIR OUT AT A TIME, AND AGAINST A PERMUTATION NULL?

WHY. T-526.3 found that picking a config by the WORST of two eras' standardised yearly ratios (M, maximin) beats picking by their mean (A) on 27 cells (13 won, 6 lost, 8 tied) and stands above a random
pick in 21 of 27. The cloud agent dn-05 (docs/reports/cloud_dn-05-campaign-design.md, experiment E0) and dn-01 D6 called it WEAK: nine pairs, cells of one pair are dependent, the rule was chosen AFTER a miss.
Stage 0a of the campaign project costs no new run: it re-reads the cached metrics (logs/t509/metrics_<leg>.json) and asks two things. (1) LEAVE ONE PAIR OUT: does M : A stay in M's favour when
any single pair is removed (a flip needs A to win more cells than M)? (2) A PERMUTATION NULL: shuffle, inside every leg and every era SEPARATELY, which candidate carries which metrics (the link
between a candidate's behaviour in different eras is destroyed, a leg's three folds stay dependent as they are), redo all folds and count the cells where M's pick stands above a random pick; where
does the observed count stand in that distribution? Same cells, same instrument (scripts/t526_selectors.py), nothing new except the resampling.

    python -X utf8 scripts/t528_stage0a.py --report --write docs/reports/T528_stage0a.txt
    python -X utf8 scripts/t528_stage0a.py --self-test
"""
# table:ok - the rows are a robustness check of a selection rule on cached cells; counts of won / lost / tied cells stand in every row, the verdict is the paired count
from __future__ import annotations

import argparse
import io
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

N_PERM = 2000
SEED = 528


def leave_one_out(cells: list, legs) -> list:
    """Per left-out leg: the paired count M : A on the yearly standing over the remaining cells and the hit counts (standing above 0.5) of M and A. state: 'M' (M wins more cells), 'A' (A wins more:
    a FLIP), '=' (equal)."""
    import t526_selectors as S
    out = []
    for leg in legs:
        cs = [c for c in cells if c["leg"] != leg]
        w, l, t = S.paired(cs, "M", "A")
        out.append({"leg": leg, "cells": len(cs), "M_over_A": (w, l, t), "hits_M": S.vs_control(cs, "M")[0], "hits_A": S.vs_control(cs, "A")[0],
                    "state": "M" if w > l else ("A" if l > w else "=")})
    return out


def permute_tabs(tabs: dict, rnd: random.Random) -> dict:
    """The tables with, per leg and per era SEPARATELY, the metrics of the pool's candidates shuffled among the candidates (the champion, the no-op and candidates outside the pool stay as they are):
    a candidate keeps no behaviour between eras, a metric tuple of one era stays together."""
    import t526_selectors as S
    out = {}
    for leg, tab in tabs.items():
        names = S.pool3(tab)
        new = {nm: dict(v) for nm, v in tab.items()}
        for e in S.ERAS:
            order = names[:]
            rnd.shuffle(order)
            for nm, src in zip(names, order):
                new[nm][e] = tab[src][e]
        out[leg] = new
    return out


def counts(cells: list) -> dict:
    """M, A, S hit counts (standing above 0.5 on the held-out era) and the paired M : A, A : S over the cells."""
    import t526_selectors as S
    return {"M": S.vs_control(cells, "M")[0], "A": S.vs_control(cells, "A")[0], "S": S.vs_control(cells, "S")[0], "MA": S.paired(cells, "M", "A"), "AS": S.paired(cells, "A", "S")}


def null_distribution(tabs: dict, n_perm: int = N_PERM, seed: int = SEED) -> dict:
    """{'M': [hit counts], 'A': [...], 'S': [...], 'MA': [wins of M over A minus wins of A over M]} over n_perm shuffles (deterministic for a seed)."""
    import t526_selectors as S
    rnd = random.Random(seed)
    out = {"M": [], "A": [], "S": [], "MA": []}
    for _ in range(n_perm):
        cells = S.fold_cells(permute_tabs(tabs, rnd))
        c = counts(cells)
        for r in ("M", "A", "S"):
            out[r].append(c[r])
        out["MA"].append(c["MA"][0] - c["MA"][1])
    return out


def p_upper(dist: list, observed: float) -> float:
    """The share of the null at or above the observed value, the observed one counted in (the add-one estimator: never exactly zero)."""
    return (1 + sum(1 for x in dist if x >= observed)) / float(1 + len(dist))


def percentile_of(dist: list, observed: float) -> float:
    """Where the observed value stands in the null (share strictly below plus half the ties), in percent."""
    return 100.0 * (sum(1 for x in dist if x < observed) + 0.5 * sum(1 for x in dist if x == observed)) / len(dist)


def judge(loo: list, obs: dict, null: dict) -> list:
    """predict_1003g against the numbers."""
    fav = sum(1 for r in loo if r["state"] == "M")
    flips = sum(1 for r in loo if r["state"] == "A")
    pM = p_upper(null["M"], obs["M"])
    pct = percentile_of(null["M"], obs["M"])
    out = [("e0a парное M : A остаётся в пользу M (M выигрывает больше ячеек, чем A) не менее чем в 7 из 9 исключений пары", "СБЫЛОСЬ" if fav >= 7 else "ПРОМАХ", "в пользу M %d, переворотов %d, ровно %d из %d" % (fav, flips, len(loo) - fav - flips, len(loo))),
           ("e0b наблюдаемое число ячеек, где выбор M выше случайного (%d из 27), выше 95-го процентиля перестановочного нуля (p не больше 0.05)" % obs["M"], "СБЫЛОСЬ" if pM <= 0.05 else "ПРОМАХ",
            "положение %.1f%%, p = %.4f; ноль: медиана %.0f, 95-й процентиль %.0f" % (pct, pM, sorted(null["M"])[len(null["M"]) // 2], sorted(null["M"])[int(0.95 * (len(null["M"]) - 1))])),
           ("УБИВАЕТ: M : A переворачивается (A выигрывает больше ячеек, чем M) в трёх и более исключениях пары - maximin перестаёт быть умолчанием, остаётся A", "СРАБОТАЛО" if flips >= 3 else "не сработало", "переворотов %d" % flips)]
    return out


def report(tabs=None, per_leg=None, legs=None, n_perm: int = N_PERM) -> str:
    import t526_selectors as S
    legs = list(legs or S.LEGS9)
    if tabs is None:
        per_leg, tabs = S.collect(legs)
    cells = S.fold_cells(tabs)
    obs = counts(cells)
    loo = leave_one_out(cells, legs)
    null = null_distribution(tabs, n_perm)
    L = ["T-528 ЭТАП 0а: ПРОЧНОСТЬ ПРАВИЛА maximin (T-526.3) - ПО ОДНОЙ ПАРЕ ВНЕ И ПРОТИВ ПЕРЕСТАНОВОЧНОГО НУЛЯ (scripts/t528_stage0a.py, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: кэши метрик T-509 (logs/t509/metrics_<нога>.json) тех же девяти пар, те же %d ячеек (нога, отложенная эпоха), тот же прибор scripts/t526_selectors.py; новых прогонов нет. "
         "Правила: A - среднее двух эпох выбора (стандартизовано в эре), M - наименьшее из двух (maximin), S - одна эпоха (нынешняя практика)." % len(cells), "",
         "0. ВОСПРОИЗВЕДЕНИЕ T-526.3 (должно совпасть с docs/reports/T526_multiera.txt)",
         "   выше случайного: A %d, M %d, S %d из %d; парное M : A (M лучше / A лучше / ничья) %d / %d / %d; A : S %d / %d / %d" % (obs["A"], obs["M"], obs["S"], len(cells), *obs["MA"], *obs["AS"]), "",
         "1. ПО ОДНОЙ ПАРЕ ВНЕ (парное M : A по годовому отношению на оставшихся ячейках; 'M' - M выигрывает больше, 'A' - переворот)",
         "   %-8s | %-5s | %-18s | %-8s | %-8s | %s" % ("вне пара", "ячеек", "M лучше/A лучше/ничья", "M выше 0.5", "A выше 0.5", "состояние")]
    for r in loo:
        L.append("   %-8s | %5d | %-18s | %-8d | %-8d | %s" % (r["leg"], r["cells"], "%d / %d / %d" % r["M_over_A"], r["hits_M"], r["hits_A"], r["state"]))
    L.append("")
    L.append("2. ПЕРЕСТАНОВОЧНЫЙ НОЛЬ (%d перестановок, зерно %d: внутри каждой ноги и каждой эпохи отдельно метрики кандидатов перемешаны между кандидатами, связь поведения между эпохами уничтожена)" % (n_perm, SEED))
    L.append("   %-4s | %-9s | %-26s | %-9s | %s" % ("", "наблюдено", "ноль: медиана / 95-й проц. / макс", "положение", "p (не меньше наблюдённого)"))
    for r in ("M", "A", "S"):
        d = sorted(null[r])
        L.append("   %-4s | %-9d | %-26s | %8.1f%% | %.4f" % (r, obs[r], "%.0f / %.0f / %.0f" % (d[len(d) // 2], d[int(0.95 * (len(d) - 1))], d[-1]), percentile_of(null[r], obs[r]), p_upper(null[r], obs[r])))
    dma = sorted(null["MA"])
    L.append("   M : A (выигрыши M минус выигрыши A) | наблюдено %d | ноль: медиана %.0f / 95-й проц. %.0f | положение %.1f%% | p %.4f" % (
        obs["MA"][0] - obs["MA"][1], dma[len(dma) // 2], dma[int(0.95 * (len(dma) - 1))], percentile_of(null["MA"], obs["MA"][0] - obs["MA"][1]), p_upper(null["MA"], obs["MA"][0] - obs["MA"][1])))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-528 ЭТАПА 0а (predict_1003g, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, verdict_, num in judge(loo, obs, null):
        L.append("   (%s) - %s: %s" % (what, verdict_, num))
    L.append("ГРАНИЦА КОРПУСА: девять пар на двух лентах (early и mid - Dukascopy, ours - лента Робо), ячейки одной пары зависимы (перестановочный ноль это сохраняет, а исключение пары проверяет прямо); правило M выбрано ПОСЛЕ промаха "
             "m4, значит доказательство вперёд даёт только прогноз на новой ноге, а не этот пересчёт. Этап 0а отвечает на 'держится ли зацепка без одной пары и выше ли она перемешанного нуля', не на 'работает ли maximin на новых данных'.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    import t526_selectors as S
    # leave_one_out: M beats A in legs L0..L2 cells except those of L2, where A beats M; removing L2 leaves M strictly ahead, removing L0 keeps M ahead, and a flip is flagged
    def cl(leg, held, m, a):
        return {"leg": leg, "held": held, "n": 20, "M": {"s_yearly": m}, "A": {"s_yearly": a}, "S": {"s_yearly": 0.5}}
    cells = [cl("L0", h, 0.9, 0.5) for h in S.ERAS] + [cl("L1", h, 0.8, 0.6) for h in S.ERAS] + [cl("L2", h, 0.2, 0.7) for h in S.ERAS]
    loo = {r["leg"]: r for r in leave_one_out(cells, ["L0", "L1", "L2"])}
    assert loo["L2"]["M_over_A"] == (6, 0, 0) and loo["L2"]["state"] == "M" and loo["L2"]["cells"] == 6
    assert loo["L0"]["M_over_A"] == (3, 3, 0) and loo["L0"]["state"] == "=" and loo["L1"]["M_over_A"] == (3, 3, 0)
    cells_f = [cl("L0", h, 0.2, 0.9) for h in S.ERAS] + [cl("L1", h, 0.1, 0.6) for h in S.ERAS]
    assert leave_one_out(cells_f, ["L0"])[0]["state"] == "A" and leave_one_out(cells_f, ["L0"])[0]["hits_M"] == 0 and leave_one_out(cells_f, ["L0"])[0]["hits_A"] == 3
    # p_upper and percentile_of: add-one estimator, ties count half
    assert p_upper([1, 2, 3, 4], 5) == 1 / 5.0 and p_upper([1, 2, 3, 4], 1) == 1.0 and p_upper([], 3) == 1.0
    assert percentile_of([1, 2, 3, 4], 2.5) == 50.0 and percentile_of([2, 2], 2) == 50.0 and percentile_of([1, 2, 3, 4], 9) == 100.0
    # permute_tabs: per leg and era the multiset of metric tuples is preserved, the champion and the no-op stay put, eras are shuffled independently, a seed gives the same shuffle
    rr = random.Random(5)
    names = ["c%02d" % i for i in range(12)]
    tab = {nm: {e: {"income": 1.0 + i, "floor": 1.0, "trades": 5, "yearly": float(i) + 0.1 * k} for k, e in enumerate(S.ERAS)} for i, nm in enumerate(names)}
    tab["champion"] = {e: {"income": 9.0, "floor": 1.0, "trades": 1, "yearly": 99.0} for e in S.ERAS}
    tab["noop"] = {e: {"income": 0.0, "floor": 1.0, "trades": 0, "yearly": 0.0} for e in S.ERAS}
    p1 = permute_tabs({"X": tab}, random.Random(1))["X"]
    p2 = permute_tabs({"X": tab}, random.Random(1))["X"]
    assert p1 == p2, "the same seed must give the same shuffle"
    for e in S.ERAS:
        assert sorted(p1[nm][e]["yearly"] for nm in names) == sorted(tab[nm][e]["yearly"] for nm in names)
    assert p1["champion"] == tab["champion"] and p1["noop"] == tab["noop"]
    assert any(p1[nm]["early"]["yearly"] != tab[nm]["early"]["yearly"] for nm in names), "nothing was shuffled"
    # the yearly of candidate i in era k is i + 0.1 k, so int(yearly) is the SOURCE candidate: every era is a real shuffle, and the shuffles of two eras differ (independent)
    src = {e: [int(p1[nm][e]["yearly"] + 1e-9) for nm in names] for e in S.ERAS}
    assert all(src[e] != list(range(12)) for e in S.ERAS), "every era must actually be shuffled"
    assert src["early"] != src["mid"] and src["mid"] != src["ours"], "the eras must be shuffled independently of each other"
    # a world with real transfer: the observed M hit count sits far above its permutation null; a world of unrelated eras: it does not
    sig, noi = {}, {}
    for i in range(9):
        ts, tn = {}, {}
        for k in range(24):
            q = rr.uniform(0, 3)
            ts["c%02d" % k] = {e: {"income": 100.0 * (1 + q), "floor": 100.0, "trades": 10, "yearly": q + rr.gauss(0, 0.25)} for e in S.ERAS}
            tn["c%02d" % k] = {e: {"income": 100.0, "floor": 100.0, "trades": 10, "yearly": rr.gauss(0, 1.0)} for e in S.ERAS}
        sig["L%d" % i], noi["L%d" % i] = ts, tn
    cs_sig, cs_noi = S.fold_cells(sig), S.fold_cells(noi)
    assert len(cs_sig) == 27 == len(cs_noi)
    o_sig, o_noi = counts(cs_sig), counts(cs_noi)
    n_sig, n_noi = null_distribution(sig, 300, 7), null_distribution(noi, 300, 7)
    assert len(n_sig["M"]) == 300 and null_distribution(sig, 300, 7)["M"] == n_sig["M"], "a seed must reproduce the null"
    assert o_sig["M"] >= 24 and p_upper(n_sig["M"], o_sig["M"]) < 0.02, (o_sig, p_upper(n_sig["M"], o_sig["M"]))
    assert p_upper(n_noi["M"], o_noi["M"]) > 0.02 or o_noi["M"] < 20, (o_noi, p_upper(n_noi["M"], o_noi["M"]))
    # the judge on hand-made numbers: robust (7 of 9 and p small) is 'СБЫЛОСЬ' twice and the kill stays quiet; three flips fire the kill
    nul = {"M": [10] * 100, "A": [10] * 100, "S": [10] * 100, "MA": [0] * 100}
    good = [{"state": "M"} for _ in range(8)] + [{"state": "="}]
    got = judge(good, {"M": 21, "A": 15, "S": 18, "MA": (13, 6, 8)}, nul)
    assert [v for _, v, _ in got] == ["СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало"], got
    two = [{"state": "A"}] * 2 + [{"state": "M"}] * 7                                          # two flips do not kill, three do
    assert judge(two, {"M": 21, "A": 15, "S": 18, "MA": (13, 6, 8)}, nul)[2][1] == "не сработало"
    assert judge([{"state": "M"}] * 6 + [{"state": "="}] * 3, {"M": 21, "A": 15, "S": 18, "MA": (13, 6, 8)}, nul)[0][1] == "ПРОМАХ"      # 6 of 9 in M's favour is a miss, 7 holds
    assert judge([{"state": "M"}] * 7 + [{"state": "="}] * 2, {"M": 21, "A": 15, "S": 18, "MA": (13, 6, 8)}, nul)[0][1] == "СБЫЛОСЬ"
    bad = [{"state": "A"}] * 3 + [{"state": "M"}] * 6
    got = judge(bad, {"M": 10, "A": 15, "S": 18, "MA": (6, 13, 8)}, nul)                       # M as high as the (degenerate) null: no signal
    assert [v for _, v, _ in got] == ["ПРОМАХ", "ПРОМАХ", "СРАБОТАЛО"], got
    txt = report(tabs=sig, per_leg={}, legs=list(sig), n_perm=50)
    assert "ПРЕДСКАЗАНИЯ T-528 ЭТАПА 0а" in txt and "ПЕРЕСТАНОВОЧНЫЙ НОЛЬ" in txt and "ГРАНИЦА КОРПУСА" in txt and "%%" not in txt
    print("t528_stage0a self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--perms", type=int, default=N_PERM)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.report:
        text = report(n_perm=a.perms)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("отчёт: %s" % a.write)
        else:
            sys.stdout.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
