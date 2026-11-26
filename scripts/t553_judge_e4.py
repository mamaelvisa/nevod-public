# -*- coding: utf-8 -*-
"""T-553: THE JUDGE OF STAGE 2 (experiment E4 of the T-528 campaign, design dn-05 section 3.7): select on three periods, judge on the fourth.

Four periods per pair, the SAME 100 fresh random configs (seed 1004) on each:
    F1 2008-02-01..2010-05-20   stage 2 (scripts/t553_stage2.py, documents logs/t485_hist/pool)
    F2 early 2010-05-20..2014-12-01   stage 1 (the warm metric cache logs/t509/metrics_fresh_<SYM>.json, read-only)
    F3 2014-12-01..2022-05-01   stage 2
    F4 ours 2022-06-01..2026-07-15   stage 1 (the farm cards, same cache)
A CELL is (pair, held-out fold): the picks are made on the other three folds and judged on the held-out one among the candidates that passed the gate. Four rotations per pair, so
P pairs give 4P cells (8 for the two pairs of 05.10).

THE RULES, FIXED IN THIS FILE BEFORE ANY F1 OR F3 CELL EXISTED (05.10 23:00; the numbers of the predictions are those of T-553 predict_1005a):
  gate     (structural, the same for every arm): income > 0 in every selection fold AND floor in every selection fold <= 3 x the median floor of the whole search set in that fold; a pick
           that would have stopped out has no finite floor and fails the gate. The survivors are the set the selection is made FROM and the statistics are computed ON.
  arms     on the in-fold robust z (median, IQR) of the yearly income/floor ratio of the survivors, over the three selection folds:
              A  the largest mean of the three z;   M  the largest minimum (maximin);   Q  the largest second-worst (the middle of the three).
  K        the comparator BUILT THE SAME WAY (T-495: the incumbent champion is in-sample on F4 and is no opponent): the campaign's own rule on the selection folds only - the largest mean RAW
           yearly ratio among the survivors.
  R1       the control "mean of the set": the mean held-out yearly ratio of the survivors; a pick WINS a cell when its held-out ratio is above it (ties lose).
  pre-check  the ranking pre-check (scripts/rank_signal.py) on the selection folds themselves: each of the six directed pairs of selection folds (z-values, the survivors); the ranking of a
           cell is PERMITTED when at least 4 of the 6 are allowed (rho > 0.4 and drift/spread < 1.0). A cell whose ranking is not permitted is printed and counted apart: the search output of
           such a cell is not usable (CLAUDE.md), whatever the pick scored.
  best arm the arm with the most wins against R1 over all cells (ties: A, M, Q).
  null     R2, EXACT (no sampling): the number of cells the best arm wins against R1 has, under a random pick, the Poisson-binomial distribution of the cells' own win shares; its upper tail at
           the observed count is the p of the arm.

THE PREDICTION OF T-553 (predict_1005a, scaled from three pairs to two: 9 of 12 -> 6 of 8, 7 of 12 -> 5 of 8, 6 of 12 -> 4 of 8), scored by number at the end of the report:
  (1) the best arm beats R1 in at least 6 of 8 cells;  (2) and beats K in at least 5 of 8;  (3) the worst-fold floor of the pick is not above 0.8 x the comparator's for both pairs;
  (4) the pick's yearly ratio on the held-out F3 is not above 0.35 for both pairs.  KILLER: the best arm beats R1 in at most 4 of 8: selection adds nothing over averaging, nothing is
  deployed, the champions stay, the result is published as negative.  (E5, the start-offset test, only if E4 passes.)  A champion is NEVER replaced without the operator's word.

    python -X utf8 scripts/t553_judge_e4.py --status                 # how many cells of each fold each pair has (read-only)
    python -X utf8 scripts/t553_judge_e4.py --run [--pairs A,B]      # judge, print and write docs/reports/T553_e4_judge.txt
    python -X utf8 scripts/t553_judge_e4.py --self-test
"""
# table:ok - the table judges selection arms by the held-out standing of their pick, paired by cell against the controls; income, floor and trades are columns of it, not a lever run
from __future__ import annotations

import argparse
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

FOLDS = ("F1", "F2", "F3", "F4")
FOLD_LABEL = {"F1": "F1 2008-02-01..2010-05-20", "F2": "F2 (early) 2010-05-20..2014-12-01", "F3": "F3 2014-12-01..2022-05-01", "F4": "F4 (ours) 2022-06-01..2026-07-15"}
STAGE1_ERA = {"early": "F2", "ours": "F4"}              # the eras of the stage 1 cache that are folds of stage 2
ARMS = ("A", "M", "Q")
ARM_TEXT = {"A": "A: наибольшее среднее z трёх периодов выбора", "M": "M: наибольший минимум z (maximin)", "Q": "Q: наибольшее второе снизу z",
            "K": "K: сырое годовое отношение, среднее по периодам выбора (правило кампании)"}
EXCLUDE = ("champion", "noop")
GATE_FLOOR_X = 3.0              # the gate: floor in each selection fold <= this x the median floor of the search set in that fold (design dn-05 3.3)
MIN_SET = 8                     # a cell with fewer survivors than this is not judged (t526_selectors.MIN_POOL)
PRECHECK_NEED = 4               # of the six directed pairs of selection folds this many must pass rank_signal for the ranking of a cell to be permitted
NEED_R1 = 0.75                  # predict_1005a (1): share of cells the best arm must win against R1 (9 of 12 -> 6 of 8)
NEED_K = 7.0 / 12.0             # predict_1005a (2): share of cells against K (7 of 12 -> 5 of 8)
KILL_R1 = 0.5                   # predict_1005a killer: at most this share of cells against R1 (6 of 12 -> 4 of 8)
FLOOR_X = 0.8                   # predict_1005a (3)
F3_CAP = 0.35                   # predict_1005a (4)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T553_e4_judge.txt")


def _ok(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _entry_ok(e) -> bool:
    return isinstance(e, dict) and all(_ok(e.get(k)) for k in ("income", "floor", "yearly"))


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the table: {name: {fold: {yearly, income, floor, trades}}}
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def pool4(table: dict) -> list:
    """The candidates with finite income, floor and yearly ratio in ALL FOUR folds (champion and no-op out), sorted by name."""
    return sorted(nm for nm, v in table.items() if nm not in EXCLUDE and all(_entry_ok(v.get(f)) for f in FOLDS))


def gate(table: dict, names: list, sel: tuple, x: float = GATE_FLOOR_X) -> list:
    """The survivors: income > 0 in every selection fold and floor <= x * (median floor of ALL `names` in that fold) in every selection fold."""
    med = {f: statistics.median([table[nm][f]["floor"] for nm in names]) for f in sel}
    return [nm for nm in names if all(table[nm][f]["income"] > 0 and table[nm][f]["floor"] <= x * med[f] for f in sel)]


def zmap(table: dict, names: list, fold: str):
    """{name: robust z of the yearly ratio inside the fold over `names`} or None when the fold has no spread (t509_rank_transfer._z)."""
    import t509_rank_transfer as T9
    z = T9._z([table[nm][fold]["yearly"] for nm in names])
    return None if z is None else dict(zip(names, z))


def arm_pick(table: dict, surv: list, sel: tuple, arm: str):
    """The pick of arm A, M or Q among `surv` on the selection folds `sel`; None when a fold has no spread."""
    zs = [zmap(table, surv, f) for f in sel]
    if any(z is None for z in zs):
        return None

    def score(nm):
        v = sorted(z[nm] for z in zs)
        if arm == "A":
            return sum(v) / float(len(v))
        if arm == "M":
            return v[0]
        if arm == "Q":
            return v[1] if len(v) > 1 else v[0]
        raise ValueError("unknown arm %r" % arm)
    return min(surv, key=lambda nm: (-score(nm), nm))        # rank:ok - the arms ARE the selection; precheck() measures whether the ranking of the cell is permitted and the cell says so


def comparator_pick(table: dict, surv: list, sel: tuple):
    """K: the campaign's own rule on the same survivors and the same selection folds - the largest mean RAW yearly ratio."""
    return min(surv, key=lambda nm: (-sum(table[nm][f]["yearly"] for f in sel) / float(len(sel)), nm))        # rank:ok - the comparator IS a selection, judged by the same cells


def precheck(table: dict, surv: list, sel: tuple) -> dict:
    """The ranking pre-check of rank_signal inside the selection folds: every directed pair (x, y) of selection folds on the robust z of the survivors."""
    import rank_signal as RS
    zs = {f: zmap(table, surv, f) for f in sel}
    sigs = []
    for x in sel:
        for y in sel:
            if x == y:
                continue
            if zs[x] is None or zs[y] is None:
                sigs.append({"name": "%s->%s" % (x, y), "allowed": False, "verdict": "нулевой разброс"})
                continue
            sigs.append(RS.signal([zs[x][nm] for nm in surv], [zs[y][nm] for nm in surv], "%s->%s" % (x, y)))
    k = sum(1 for s in sigs if s.get("allowed"))
    return {"signals": sigs, "allowed": k, "of": len(sigs), "permitted": k >= PRECHECK_NEED}


def judge_pick(table: dict, surv: list, held: str, pick: str) -> dict:
    """Where the pick stands on the held-out fold among the OTHER survivors (ratio, income, floor), the raw numbers, the trades against the set median (t526_selectors.judge)."""
    import t526_selectors as S26
    return S26.judge(table, surv, held, pick)


def cell(table: dict, names: list, held: str) -> dict:
    """One cell: the gate, the pre-check, the picks of A, M, Q and K, each judged on the held-out fold, and the control R1."""
    sel = tuple(f for f in FOLDS if f != held)
    surv = gate(table, names, sel)
    row = {"held": held, "sel": sel, "n": len(names), "n_gate": len(surv)}
    if len(surv) < MIN_SET:
        row["skip"] = "после ворот %d кандидатов, меньше %d" % (len(surv), MIN_SET)
        return row
    picks = {arm: arm_pick(table, surv, sel, arm) for arm in ARMS}
    if any(p is None for p in picks.values()):
        row["skip"] = "в периоде выбора нет разброса"
        return row
    picks["K"] = comparator_pick(table, surv, sel)
    held_y = [table[nm][held]["yearly"] for nm in surv]
    row["pre"] = precheck(table, surv, sel)
    row["picks"] = picks
    row["r1_mean"] = sum(held_y) / float(len(held_y))
    row["r1_median"] = statistics.median(held_y)
    row["p_win"] = sum(1 for y in held_y if y > row["r1_mean"] + 1e-12) / float(len(held_y))        # the chance of a RANDOM pick to win the cell against R1
    for arm in ARMS + ("K",):
        row[arm] = judge_pick(table, surv, held, picks[arm])
    return row


def cells_of(tabs: dict) -> list:
    """Cells of every pair: [{'leg', ... cell ...}] in pair then fold order; a pair with fewer than MIN_SET complete candidates gives one 'skip' row."""
    out = []
    for leg, tab in tabs.items():
        names = pool4(tab)
        if len(names) < MIN_SET:
            out.append({"leg": leg, "held": None, "n": len(names), "skip": "кандидатов с четырьмя периодами %d, меньше %d" % (len(names), MIN_SET)})
            continue
        for held in FOLDS:
            row = cell(tab, names, held)
            row["leg"] = leg
            out.append(row)
    return out


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the verdict
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def judged(cells: list) -> list:
    return [c for c in cells if "picks" in c]


def wins_r1(cells: list, arm: str) -> int:
    return sum(1 for c in judged(cells) if c[arm]["yearly"] > c["r1_mean"] + 1e-12)


def wins_k(cells: list, arm: str) -> tuple:
    """(arm's pick has the higher held-out yearly ratio than K's, lower, equal) - the pick against the comparator's pick on the SAME held-out fold; a coincident pick is a tie."""
    w = l = t = 0
    for c in judged(cells):
        a, k = c[arm]["yearly"], c["K"]["yearly"]
        if c["picks"][arm] == c["picks"]["K"] or abs(a - k) < 1e-12:
            t += 1
        elif a > k:
            w += 1
        else:
            l += 1
    return w, l, t


def best_arm(cells: list) -> str:
    return max(ARMS, key=lambda a: (wins_r1(cells, a), -ARMS.index(a)))


def pb_tail(ps: list, k: int) -> float:
    """P(W >= k) for W the sum of independent Bernoulli(p_i): the EXACT distribution by convolution (the null R2: a random pick wins cell i with probability p_i)."""
    dist = [1.0]
    for p in ps:
        nd = [0.0] * (len(dist) + 1)
        for i, d in enumerate(dist):
            nd[i] += d * (1.0 - p)
            nd[i + 1] += d * p
        dist = nd
    return sum(dist[max(k, 0):])


def null_p(cells: list, arm: str) -> float:
    cs = judged(cells)
    return pb_tail([c["p_win"] for c in cs], wins_r1(cells, arm))


def need(share: float, n: int) -> int:
    """The scaled threshold: share x cells rounded UP (9 of 12 -> 6 of 8)."""
    return int(math.ceil(share * n - 1e-9))


def worst_floor(cells: list, leg: str, arm: str):
    """The largest held-out floor the picks of `arm` needed across the pair's folds."""
    v = [c[arm]["floor"] for c in judged(cells) if c["leg"] == leg]
    return max(v) if v else None


def score(cells: list) -> dict:
    """The prediction of T-553 (predict_1005a) against the judged cells; every item is a number and a verdict word."""
    cs = judged(cells)
    n = len(cs)
    legs = sorted({c["leg"] for c in cs})
    out = {"n": n, "legs": legs, "best": None, "items": [], "killed": None}
    if n == 0:
        return out
    b = best_arm(cs)
    out["best"] = b
    w1 = wins_r1(cs, b)
    wk, lk, tk = wins_k(cs, b)
    n1, nk, kill = need(NEED_R1, n), need(NEED_K, n), int(math.floor(KILL_R1 * n + 1e-9))
    out["items"].append(("(1) лучшая рука %s бьёт контроль R1 (среднее по набору) не меньше чем в %d ячейках из %d" % (b, n1, n), w1 >= n1, "%d из %d" % (w1, n)))
    out["items"].append(("(2) и бьёт контроль K, собранный так же, не меньше чем в %d из %d" % (nk, n), wk >= nk, "%d, проиграла %d, ничьих %d" % (wk, lk, tk)))
    rows = []
    for leg in legs:
        fa, fk = worst_floor(cs, leg, b), worst_floor(cs, leg, "K")
        rows.append((leg, fa, fk, (fa / fk) if (fa is not None and fk) else None))
    out["floor_rows"] = rows
    out["items"].append(("(3) худший по периодам пол выбора не выше %.1f пола контроля K у каждой пары" % FLOOR_X,
                         all(r[3] is not None and r[3] <= FLOOR_X + 1e-12 for r in rows), "; ".join("%s %s" % (r[0], ("%.2f" % r[3]) if r[3] is not None else "-") for r in rows)))
    f3 = [(c["leg"], c[b]["yearly"]) for c in cs if c["held"] == "F3"]
    out["f3_rows"] = f3
    out["items"].append(("(4) годовое отношение выбора на отложенном F3 не выше %.2f у каждой пары" % F3_CAP, bool(f3) and all(v <= F3_CAP + 1e-12 for _, v in f3),
                         "; ".join("%s %.2f" % x for x in f3) or "нет ячеек F3"))
    out["killed"] = w1 <= kill
    out["kill_text"] = "УБИЙЦА: лучшая рука бьёт R1 не более чем в %d ячейках из %d" % (kill, n)
    out["w1"], out["wk"], out["lk"], out["tk"], out["p"] = w1, wk, lk, tk, null_p(cs, b)
    return out


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the data
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def stage1_cells(sym: str) -> dict:
    """F2 and F4 from the WARM metric cache of stage 1, read the way a peek reads it: the file, never metrics() (the chain's threads are the only writer)."""
    import t509_rank_transfer as T9
    out = {}
    for key, v in T9.cache_load(sym, "fresh").items():
        parts = key.split("|")
        if len(parts) != 4 or parts[1] not in STAGE1_ERA or not v.get("m"):
            continue
        out.setdefault(parts[0], {})[STAGE1_ERA[parts[1]]] = v["m"]
    return out


def stage2_cells(sym: str, names: list, log=print) -> dict:
    """F1 and F3 from the documents of scripts/t553_stage2.py, through a cache of OUR OWN (logs/t553_stage2/metrics_<SYM>.json): the floor is a search over the piggy-bank machine, seconds a cell."""
    import io
    import json
    import t553_stage2 as S
    T = S.patch_eras()
    T9 = S._t9()
    path = os.path.join(S.STORE, "metrics_%s.json" % sym)
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
        cells = d["cells"] if d.get("v") == T9.METRIC_V else {}
    except (OSError, ValueError, KeyError):
        cells = {}

    def save():
        os.makedirs(S.STORE, exist_ok=True)
        tmp = path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": T9.METRIC_V, "cells": cells}, f)
        os.replace(tmp, path)
    out = {}
    for fold in ("F1", "F3"):
        d0, d1 = S.FOLDS[fold]
        a, b = T._ep(d0), T._ep(d1)
        for nm in names:
            p = S.doc_path(sym, fold, nm)
            if not os.path.exists(p):
                continue
            m = T9.cached_cell(cells, "%s|%s|%d|%d" % (nm, fold, a, b), p, lambda p=p, a=a, b=b: T9._metric(T9._load_gz(p), a, b), save)
            if m:
                out.setdefault(nm, {})[fold] = m
    return out


def collect(pairs, log=print) -> dict:
    """{pair: {name: {fold: metric}}} for the pairs; a candidate keeps the folds it has."""
    import t553_stage2 as S
    tabs = {}
    for sym in pairs:
        names = S.candidate_names(sym)
        merged = {}
        for src in (stage1_cells(sym), stage2_cells(sym, names, log)):
            for nm, folds in src.items():
                if nm in names:
                    merged.setdefault(nm, {}).update(folds)
        tabs[sym] = merged
    return tabs


def status(pairs) -> str:
    import t553_stage2 as S
    tabs = collect(pairs)
    L = ["T-553 СУД E4: сколько ячеек каждого периода у пар (прочитано, ничего не посчитано заново, кроме метрик документов F1 и F3 через свой кэш)"]
    for sym in pairs:
        tab = tabs[sym]
        names = S.candidate_names(sym)
        cnt = {f: sum(1 for nm in names if _entry_ok(tab.get(nm, {}).get(f))) for f in FOLDS}
        L.append("  %-7s кандидатов %d: %s; со всеми четырьмя %d" % (sym, len(names), ", ".join("%s %d" % (f, cnt[f]) for f in FOLDS), len(pool4(tab))))
    return "\n".join(L)


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def _p(x) -> str:
    return "  -  " if x is None else "%5.2f" % x


def render(cells: list, pairs, sc: dict, source: str = "кэш метрик свежего набора и документы T-553") -> str:
    import provenance
    cs = judged(cells)
    legs = sorted({c["leg"] for c in cs})
    L = ["T-553 ЭТАП 2 КАМПАНИИ T-528: СУД E4 - ОТБОР ПО ТРЁМ ПЕРИОДАМ, СУД НА ЧЕТВЁРТОМ",
         provenance.stamp(profile="кэш метрик свежего набора (logs/t509/metrics_fresh_<пара>.json) для F2 и F4, документы scripts/t553_stage2.py (logs/t485_hist/pool) через кэш logs/t553_stage2 для F1 и F3; "
                                  "100 свежих настроек пары (сид 1004), чемпион и пустая правка не входят; деньги - копилка, годовое ликвидационное отношение дохода к полу",
                          units={"пар": len(pairs), "судимых ячеек": len(cs), "периодов": 4},
                          window="; ".join(FOLD_LABEL[f] for f in FOLDS), source="scripts/t553_judge_e4.py --run"), ""]
    L.append("ПРАВИЛА (записаны в прибор до первого F1 и F3, подробно в его шапке): ворота - доход больше нуля и пол не выше 3 медиан набора в каждом периоде выбора; руки " + "; ".join(ARM_TEXT[a] for a in ARMS)
             + "; контроль K: " + ARM_TEXT["K"] + "; контроль R1 - среднее по набору на отложенном периоде (выигрыш - строго выше); ранг ячейки разрешён, если из шести направленных пар периодов выбора "
             "не менее %d пропускает rank_signal; нуль R2 точный (распределение Пуассона-биномиала по долям выигрыша случайного выбора)." % PRECHECK_NEED)
    L.append("")
    L.append("1. ЯЧЕЙКИ (пара, отложенный период; положение выбора среди остальных прошедших ворота: отношение / доход / пол, в скобках годовое отношение выбора на отложенном; сделки к набору)")
    L.append("   %-7s %-4s %3s %4s %-9s | %-6s | %-34s | %-34s | %-34s | %-34s" % ("пара", "отл.", "n", "ворота", "ранг", "R1", "A", "M", "Q", "K (правило кампании)"))
    for c in cells:
        if "picks" not in c:
            L.append("   %-7s %-4s %s" % (c["leg"], c["held"] or "-", "НЕ СУДИТСЯ: " + c["skip"]))
            continue
        cols = []
        for arm in ARMS + ("K",):
            d = c[arm]
            cols.append("%s/%s/%s (%s) %s" % (_p(d["s_yearly"]).strip(), _p(d["s_income"]).strip(), _p(d["s_floor"]).strip(), ("%.2f" % d["yearly"]),
                                              ("%.1fx" % d["trades_ratio"]) if d["trades_ratio"] is not None else "-"))
        L.append("   %-7s %-4s %3d %4d %-9s | %-6s | %-34s | %-34s | %-34s | %-34s" % (c["leg"], c["held"], c["n"], c["n_gate"], ("%d из %d%s" % (c["pre"]["allowed"], c["pre"]["of"], "" if c["pre"]["permitted"] else " НЕТ")),
                                                                             "%.2f" % c["r1_mean"], *cols))
    L.append("")
    L.append("2. ПАРНЫЙ СЧЁТ ПО ЯЧЕЙКАМ (годовое отношение выбора на отложенном периоде; выигрыш / проигрыш / ничья)")
    L.append("   %-5s | %-26s | %-34s | %-26s | %-26s" % ("рука", "против R1 (выше среднего)", "против K (выше выбор правила кампании)", "положение по доходу > 0.5", "положение по полу > 0.5"))
    import t526_selectors as S26
    n = len(cs)
    for arm in ARMS:
        w1 = wins_r1(cs, arm)
        wk, lk, tk = wins_k(cs, arm)
        wi = S26.vs_control(cs, arm, "s_income")
        wf = S26.vs_control(cs, arm, "s_floor")
        L.append("   %-5s | %-26s | %-34s | %-26s | %-26s" % (arm, "%d / %d / 0 из %d" % (w1, n - w1, n), "%d / %d / %d" % (wk, lk, tk), "%d из %d" % (wi[0], n), "%d из %d" % (wf[0], n)))
    perm = [c for c in cs if c["pre"]["permitted"]]
    L.append("   ячеек с РАЗРЕШЁННЫМ рангом: %d из %d; лучшая рука на них: %s против R1" % (len(perm), n,
             ", ".join("%s %d" % (a, wins_r1(perm, a)) for a in ARMS) if perm else "нет таких ячеек"))
    L.append("")
    L.append("3. ПРЕДСКАЗАНИЕ T-553 (predict_1005a, записано до счёта) ПРОТИВ ЧИСЕЛ")
    if sc["best"] is None:
        L.append("   судимых ячеек нет")
    else:
        L.append("   лучшая рука: %s (выигрышей против R1 по рукам: %s); точный нуль R2: вероятность не менее %d выигрышей у случайного выбора p = %.3f" % (
            sc["best"], ", ".join("%s %d" % (a, wins_r1(cs, a)) for a in ARMS), sc["w1"], sc["p"]))
        for what, ok, num in sc["items"]:
            L.append("   %s - %s (%s)" % (what, "СБЫЛОСЬ" if ok else "ПРОМАХ", num))
        L.append("   %s - %s" % (sc["kill_text"], "СРАБОТАЛ: выбор по истории ничего не добавляет к усреднению, ничего не внедряется, чемпионы остаются, результат отрицательный" if sc["killed"] else "не сработал"))
    L.append("")
    L.append("ГРАНИЦА КОРПУСА: %d пар - две независимые проверки переноса порядка, общего правила для остальных пар они не докажут; один набор из 100 настроек на пару, четыре периода на ДВУХ лентах (F1, F2, F3 - Dukascopy, F4 - лента Робо, "
             "провайдер смешан с периодом), ячейки пары зависимы (одна лента на период); %d ячеек - направление, не доказательство. Замена чемпиона без слова оператора не делается; E5 (сдвиг старта) только если E4 прошёл." % (len(legs), n))
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# self-test
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def _synthetic(rnd, n=30, signal=1.0, floor_noise=0.0):
    """A pair with n candidates and four folds: a hidden quality drives the yearly ratio in every fold with weight `signal` plus noise; the floor scales with a hidden risk."""
    tab = {}
    for i in range(n):
        q = rnd.gauss(0.0, 1.0)
        risk = rnd.uniform(0.5, 1.5)
        e = {}
        for k, f in enumerate(FOLDS):
            y = 0.3 + 0.1 * signal * q + 0.1 * rnd.gauss(0.0, 1.0)
            floor = 1000.0 * risk * (1.0 + k) * (1.0 + floor_noise * rnd.random())
            e[f] = {"yearly": y, "income": y * floor, "floor": floor, "trades": 100 + i}
        tab["f_%02d" % i] = e
    tab["champion"] = {f: {"yearly": 0.5, "income": 500.0, "floor": 1000.0, "trades": 50} for f in FOLDS}
    return tab


def self_test() -> int:
    import random
    n_checks = 0

    def check(c, m):
        nonlocal n_checks
        n_checks += 1
        assert c, m
    # --- the table and the gate ------------------------------------------------------------------------------------------------
    tab = {"a": {f: {"yearly": 0.3, "income": 10.0, "floor": 100.0, "trades": 5} for f in FOLDS}}
    tab["b"] = {f: dict(tab["a"][f]) for f in FOLDS}
    tab["b"]["F2"] = {"yearly": 0.3, "income": 10.0, "floor": None, "trades": 5}            # no floor in one fold: not in the pool
    tab["champion"] = {f: dict(tab["a"][f]) for f in FOLDS}
    check(pool4(tab) == ["a"], pool4(tab))
    tab2 = {"c%d" % i: {f: {"yearly": 0.1 * i, "income": 5.0, "floor": 100.0 * (1 + i), "trades": 1} for f in FOLDS} for i in range(1, 6)}
    g = gate(tab2, sorted(tab2), ("F1", "F2", "F3"))                                       # medians of floors: 400; limit 1200: floors 200..600 all pass
    check(g == ["c1", "c2", "c3", "c4", "c5"], g)
    tab2["c5"]["F1"]["floor"] = 1300.0                                                      # above 3 x the median (400) in one selection fold: out
    check("c5" not in gate(tab2, sorted(tab2), ("F1", "F2", "F3")), "floor gate")
    check("c5" in gate(tab2, sorted(tab2), ("F2", "F3", "F4")), "the gate looks at the selection folds only")
    tab2["c5"]["F1"]["floor"] = 1200.0 + 1e-9                                               # the limit is inclusive: exactly 3 x the median stays, a hair above goes
    check("c5" not in gate(tab2, sorted(tab2), ("F1", "F2", "F3")), "limit")
    tab2["c5"]["F1"]["floor"] = 1200.0
    check("c5" in gate(tab2, sorted(tab2), ("F1", "F2", "F3")), "the limit is inclusive: exactly 3 x the median stays")
    tab2["c4"]["F2"]["income"] = 0.0
    check("c4" not in gate(tab2, sorted(tab2), ("F1", "F2", "F3")), "income gate (not above zero)")
    # --- arms: A, M, Q, K on a hand-made table (z of each fold computed by hand: p 0.64/0.64/1.03, q 1.57/1.57/-1.27, r 1.15/1.15/0.18) ----------------
    h = {}
    zvals = {"p": (0.9, 0.9, 0.9), "q": (2.0, 2.0, -1.0), "r": (1.5, 1.5, 0.2), "s": (0.1, 0.1, 0.1), "t": (-1.0, -1.0, -1.0), "u": (0.0, 0.0, 0.0), "v": (0.2, 0.2, 0.2), "w": (-0.5, -0.5, -0.5)}
    for nm, v in zvals.items():
        h[nm] = {}
        for k, f in enumerate(("F1", "F2", "F3")):
            h[nm][f] = {"yearly": 1.0 + 0.1 * v[k], "income": 10.0, "floor": 100.0, "trades": 1}
        h[nm]["F4"] = {"yearly": 1.0, "income": 10.0, "floor": 100.0, "trades": 1}
    names = sorted(h)
    sel = ("F1", "F2", "F3")
    check(arm_pick(h, names, sel, "A") == "r", arm_pick(h, names, sel, "A"))             # best mean of the three z (0.83 against 0.77 for p and 0.63 for q)
    check(arm_pick(h, names, sel, "M") == "p", arm_pick(h, names, sel, "M"))             # maximin: the one with no bad fold
    check(arm_pick(h, names, sel, "Q") == "q", arm_pick(h, names, sel, "Q"))             # second-worst: q is great in two folds
    check(comparator_pick(h, names, sel) == "r", comparator_pick(h, names, sel))         # the best mean RAW ratio
    flat = {nm: {f: {"yearly": 1.0, "income": 10.0, "floor": 100.0, "trades": 1} for f in FOLDS} for nm in names}
    check(arm_pick(flat, names, sel, "A") is None, "no spread in a selection fold: no pick")
    try:
        arm_pick(h, names, sel, "Z")
        check(False, "an unknown arm must refuse")
    except ValueError:
        check(True, "refused")
    # --- the pre-check inside the selection folds ---------------------------------------------------------------------------------
    same = {"n%02d" % i: {f: {"yearly": 0.1 + 0.01 * i, "income": 1.0, "floor": 1.0, "trades": 1} for f in FOLDS} for i in range(12)}
    pc = precheck(same, sorted(same), sel)
    check(pc["allowed"] == 6 and pc["of"] == 6 and pc["permitted"], pc["allowed"])
    anti = {nm: {f: dict(same[nm][f]) for f in FOLDS} for nm in same}
    for i, nm in enumerate(sorted(anti)):
        anti[nm]["F2"]["yearly"] = 0.1 + 0.01 * (11 - i)                                   # F2 reversed against F1 and F3
    pa = precheck(anti, sorted(anti), sel)
    check(pa["allowed"] == 2 and not pa["permitted"], pa["allowed"])                      # only F1<->F3 survive: 2 of 6 < 4
    # --- a cell, its skip paths and the control R1 -----------------------------------------------------------------------------------
    rnd = random.Random(553)
    one = _synthetic(rnd, 40, 2.0)
    c = cell(one, pool4(one), "F3")
    check(c["held"] == "F3" and c["sel"] == ("F1", "F2", "F4") and c["n"] == 40 and 8 <= c["n_gate"] <= 40 and "picks" in c, c.get("skip"))
    check(abs(c["r1_mean"] - statistics.mean([one[nm]["F3"]["yearly"] for nm in gate(one, pool4(one), c["sel"])])) < 1e-12, "R1 is the mean of the survivors on the held-out fold")
    check(0.0 <= c["p_win"] <= 1.0 and set(c) >= {"A", "M", "Q", "K", "pre", "r1_median"}, sorted(c))
    few = {nm: one[nm] for nm in sorted(one)[:5]}
    cf = cells_of({"P": few})
    check(len(cf) == 1 and "skip" in cf[0] and cf[0]["held"] is None, cf)
    tight = {nm: {f: dict(v[f]) for f in FOLDS} for nm, v in one.items() if nm != "champion"}
    for nm in list(tight)[:34]:
        tight[nm]["F1"]["income"] = -1.0                                                     # the gate removes most candidates when F1 is a selection fold
    ct = cell(tight, pool4(tight), "F3")
    check("skip" in ct and "ворот" in ct["skip"], ct)
    # --- thresholds and the exact null ---------------------------------------------------------------------------------------------------
    check(abs(pb_tail([0.5, 0.5], 2) - 0.25) < 1e-12 and abs(pb_tail([0.5, 0.5], 1) - 0.75) < 1e-12 and pb_tail([0.5], 0) == 1.0 and pb_tail([0.5], 2) == 0.0, "poisson-binomial tail")
    check(abs(pb_tail([0.2, 0.9, 0.5], 3) - 0.09) < 1e-12, pb_tail([0.2, 0.9, 0.5], 3))
    check(need(0.75, 8) == 6 and need(NEED_K, 8) == 5 and need(NEED_K, 12) == 7 and need(0.75, 12) == 9 and int(math.floor(KILL_R1 * 8)) == 4, "scaled thresholds")
    # --- a pair WITH signal: the arms win against R1 and the pre-check permits; a pair WITHOUT: the pre-check does not ------------------------------
    strong = {"P1": _synthetic(rnd, 40, 2.0), "P2": _synthetic(rnd, 40, 2.0)}
    cs = cells_of(strong)
    check(len(cs) == 8 and len(judged(cs)) == 8, (len(cs), len(judged(cs))))
    check(wins_r1(cs, "A") >= 6, wins_r1(cs, "A"))
    weak = {"P1": _synthetic(rnd, 40, 0.0), "P2": _synthetic(rnd, 40, 0.0)}
    cw = cells_of(weak)
    check(sum(1 for c in judged(cw) if c["pre"]["permitted"]) < sum(1 for c in judged(cs) if c["pre"]["permitted"]), "the pre-check separates a pair with a signal from one without")
    sc = score(cs)
    check(sc["best"] in ARMS and sc["n"] == 8 and len(sc["items"]) == 4 and sc["killed"] is False, (sc["best"], sc["killed"]))
    check(0.0 < sc["p"] < 0.5, sc["p"])
    check(score(cw)["p"] > sc["p"], (score(cw)["p"], sc["p"]))
    check(best_arm(cs) == sc["best"] and wins_r1(cs, sc["best"]) == max(wins_r1(cs, a) for a in ARMS), "the best arm has the most wins")
    # --- the scoring on hand-made cells, every threshold at its edge ----------------------------------------------------------------------------
    def mk(leg, held, y_a, y_k, r1, floor_a=100.0, floor_k=100.0):
        base = {"yearly": 0.0, "income": 0.0, "floor": 0.0, "trades": 0, "s_yearly": 0.5, "s_income": 0.5, "s_floor": 0.5, "trades_ratio": 1.0}
        c = {"leg": leg, "held": held, "picks": {"A": "x", "M": "y", "Q": "z", "K": "k"}, "r1_mean": r1, "p_win": 0.25, "pre": {"allowed": 6, "of": 6, "permitted": True}}
        for arm in ARMS:
            c[arm] = dict(base, yearly=y_a if arm == "A" else 0.0, floor=floor_a)
        c["K"] = dict(base, yearly=y_k, floor=floor_k)
        return c

    def hand(floor_a=70.0, f3=0.3, wins=6):
        out, k = [], 0
        for leg in ("U", "G"):
            for f in FOLDS:
                win = k < wins                                                                   # exactly `wins` cells have the pick above R1 (R1 is 0.2 on F3, 0.5 elsewhere)
                y = (f3 if f == "F3" else 0.9) if win else 0.1
                out.append(mk(leg, f, y, 0.2, 0.2 if f == "F3" else 0.5, floor_a=floor_a, floor_k=100.0))
                k += 1
        return out
    sh = score(hand(wins=8))
    check(sh["best"] == "A" and sh["w1"] == 8 and sh["wk"] == 8 and all(ok for _, ok, _ in sh["items"]) and sh["killed"] is False, sh["items"])      # every cell won, F3 at 0.3 is under the cap
    h5 = score(hand(wins=8, f3=0.9))
    check(h5["w1"] == 8 and h5["items"][3][1] is False and h5["items"][0][1] is True, h5["items"])                    # F3 yearly 0.9 > 0.35
    h35 = score(hand(f3=0.35))
    check(h35["items"][3][1] is True and score(hand(f3=0.3501))["items"][3][1] is False, "F3 cap is inclusive")
    check(score(hand(floor_a=80.0))["items"][2][1] is True and score(hand(floor_a=80.5))["items"][2][1] is False, "floor ratio 0.8 is inclusive")
    s5 = score(hand(wins=5, f3=0.9))
    check(s5["w1"] == 5 and s5["items"][0][1] is False and s5["killed"] is False, (s5["w1"], s5["items"][0], s5["killed"]))      # 5 of 8: below the need of 6, above the killer's 4
    s4 = score(hand(wins=4, f3=0.9))
    check(s4["w1"] == 4 and s4["killed"] is True, (s4["w1"], s4["killed"]))                                           # 4 of 8: the killer
    # --- ties against K: a coincident pick and an equal ratio ---------------------------------------------------------------------------------------
    tie = [dict(mk("U", "F1", 0.5, 0.5, 0.4), picks={"A": "k", "M": "y", "Q": "z", "K": "k"}), mk("U", "F2", 0.5, 0.5, 0.4), mk("U", "F3", 0.6, 0.5, 0.4), mk("U", "F4", 0.4, 0.5, 0.4)]
    check(wins_k(tie, "A") == (1, 1, 2), wins_k(tie, "A"))
    # --- the in-fold standardisation: a fold with a huge scale must not dominate the arms (the raw comparator K is dominated by it) ------------------------
    v1 = dict(a=1.0, b=0.5, c=0.0, d=-0.5, e=-1.0, f=-0.2, g=0.2, h=0.1)
    v2 = dict(a=-1.0, b=1.0, c=0.8, d=0.5, e=0.0, f=0.1, g=0.2, h=-0.3)
    scl = {nm: {"F1": {"yearly": 1.0 + 100.0 * v1[nm], "income": 1.0, "floor": 1.0, "trades": 1}, "F2": {"yearly": 1.0 + v2[nm], "income": 1.0, "floor": 1.0, "trades": 1},
                "F3": {"yearly": 1.0 + v2[nm], "income": 1.0, "floor": 1.0, "trades": 1}, "F4": {"yearly": 1.0, "income": 1.0, "floor": 1.0, "trades": 1}} for nm in v1}
    check(arm_pick(scl, sorted(scl), sel, "A") == "b" and comparator_pick(scl, sorted(scl), sel) == "a", (arm_pick(scl, sorted(scl), sel, "A"), comparator_pick(scl, sorted(scl), sel)))
    # --- the pre-check threshold: exactly 4 of the 6 directed pairs permit the ranking, 3 do not -----------------------------------------------------------------
    import rank_signal as RS
    keep_sig = RS.signal
    try:
        for pattern, want in (([True] * 4 + [False] * 2, True), ([True] * 3 + [False] * 3, False), ([True] * 6, True), ([False] * 6, False)):
            it = iter(pattern)
            RS.signal = lambda a, b, name="", it=it: {"allowed": next(it), "name": name}
            check(precheck(same, sorted(same), sel)["permitted"] is want, pattern)
    finally:
        RS.signal = keep_sig
    # --- ties lose against R1 (the pick's ratio equal to the mean is not a win) ------------------------------------------------------------------------------
    check(wins_r1([mk("U", "F1", 0.5, 0.2, 0.5)], "A") == 0 and wins_r1([mk("U", "F1", 0.5 + 1e-9, 0.2, 0.5)], "A") == 1, "a tie with R1 is not a win")
    eq = {nm: {f: dict(one[nm][f]) for f in FOLDS} for nm in one if nm != "champion"}
    for nm in eq:
        eq[nm]["F4"]["yearly"] = 0.3
    ceq = cell(eq, pool4(eq), "F4")
    check(abs(ceq["r1_mean"] - 0.3) < 1e-9 and ceq["p_win"] == 0.0, (ceq["r1_mean"], ceq["p_win"]))                  # nobody is above the mean when all are equal
    # --- the best arm: the most wins, ties go to A, M, Q in that order; its F3 and floor rows are ITS rows --------------------------------------------------------------
    def mk_all(leg, held, y):
        c = mk(leg, held, y, 0.2, 0.5)
        for arm in ARMS:
            c[arm] = dict(c["A"])
        return c
    ties = [mk_all("U", f, 0.9) for f in FOLDS]
    check(best_arm(ties) == "A", best_arm(ties))
    cm = []
    for leg in ("U", "G"):
        for f in FOLDS:
            c = mk(leg, f, 0.0, 0.2, 0.2)
            c["M"] = dict(c["M"], yearly=0.3 if f == "F3" else 0.9, floor=50.0)
            cm.append(c)
    sm = score(cm)
    check(sm["best"] == "M" and sm["f3_rows"] == [("U", 0.3), ("G", 0.3)] and sm["w1"] == 8, (sm["best"], sm["f3_rows"]))
    wf = [mk("U", f, 0.9, 0.2, 0.5, floor_a=fa, floor_k=100.0) for f, fa in zip(FOLDS, (50.0, 100.0, 70.0, 60.0))] + [mk("G", f, 0.9, 0.2, 0.5, floor_a=50.0, floor_k=100.0) for f in FOLDS]
    swf = score(wf)
    rows = {r[0]: r for r in swf["floor_rows"]}
    check(rows["U"][1] == 100.0 and abs(rows["U"][3] - 1.0) < 1e-12 and abs(rows["G"][3] - 0.5) < 1e-12 and swf["items"][2][1] is False, swf["floor_rows"])           # the WORST fold counts
    # --- thresholds at their edge: MIN_SET survivors are judged, one fewer is not; wins against K and R1 at the need and one below ---------------------------------------
    base = {"m%02d" % i: {f: {"yearly": 0.1 + 0.013 * ((i * 7 + k * 3) % 11), "income": 1.0, "floor": 100.0, "trades": 1} for k, f in enumerate(FOLDS)} for i in range(14)}

    def with_survivors(n_surv):
        t = {nm: {f: dict(v[f]) for f in FOLDS} for nm, v in base.items()}
        for nm in sorted(t)[n_surv:]:
            t[nm]["F1"]["income"] = -1.0                                                    # out of the gate whenever F1 is a selection fold
        return t
    c8 = cell(with_survivors(8), pool4(with_survivors(8)), "F3")
    c7 = cell(with_survivors(7), pool4(with_survivors(7)), "F3")
    check("picks" in c8 and c8["n_gate"] == 8 and "skip" in c7 and c7["n_gate"] == 7, (c8.get("skip"), c7.get("skip")))
    check(len(cells_of({"P": {nm: base[nm] for nm in sorted(base)[:8]}})) == 4 and len(cells_of({"P": {nm: base[nm] for nm in sorted(base)[:7]}})) == 1, "MIN_SET complete candidates make a pair judged")

    def hk(k_wins_n):
        out = []
        for i, (leg, f) in enumerate([(l, ff) for l in ("U", "G") for ff in FOLDS]):
            out.append(mk(leg, f, 0.9, 0.2 if i < k_wins_n else 0.95, 0.5, floor_a=70.0, floor_k=100.0))                # the pick beats K (0.9 > 0.2) in the first cells, loses (0.9 < 0.95) in the rest
        return out
    check(score(hk(5))["items"][1][1] is True and score(hk(4))["items"][1][1] is False and score(hk(5))["wk"] == 5, "the need against K is 5 of 8")
    check(score(hand(wins=6, f3=0.9))["items"][0][1] is True and score(hand(wins=5, f3=0.9))["items"][0][1] is False, "the need against R1 is 6 of 8, inclusive")
    # --- the last fold counts for the pool, the pre-check is scale-free, the best arm is the one that beats R1 (not K), the null belongs to the asked arm ----------------------
    nofour = {nm: {f: dict(v[f]) for f in FOLDS} for nm, v in base.items()}
    nofour["m00"]["F4"]["income"] = None
    check("m00" not in pool4(nofour) and "m01" in pool4(nofour), "a candidate without the fourth fold is not in the pool")
    scaled = {"s%02d" % i: {"F1": {"yearly": 0.1 + 0.01 * i, "income": 1.0, "floor": 1.0, "trades": 1}, "F2": {"yearly": 10 * (0.1 + 0.01 * i), "income": 1.0, "floor": 1.0, "trades": 1},
                            "F3": {"yearly": 100 * (0.1 + 0.01 * i), "income": 1.0, "floor": 1.0, "trades": 1}, "F4": {"yearly": 0.1, "income": 1.0, "floor": 1.0, "trades": 1}} for i in range(12)}
    check(precheck(scaled, sorted(scaled), sel)["permitted"] is True, "the pre-check runs on in-fold z: a fold ten times larger does not refuse the ranking")
    mix = []
    for i, (leg, f) in enumerate([(l, ff) for l in ("U", "G") for ff in FOLDS]):
        c = mk(leg, f, 0.6, 0.55 if i < 2 else 0.8, 0.5)                                    # A beats R1 everywhere and K in 2 cells
        c["M"] = dict(c["M"], yearly=0.4 if i == 0 else 0.9)                              # M beats R1 in 7 cells and K in 7
        mix.append(c)
    check(wins_r1(mix, "A") == 8 and wins_r1(mix, "M") == 7 and wins_k(mix, "A")[0] == 2 and wins_k(mix, "M")[0] == 7 and best_arm(mix) == "A", (wins_r1(mix, "A"), wins_r1(mix, "M"), best_arm(mix)))
    check(abs(null_p(cm, "M") - 0.25 ** 8) < 1e-15 and null_p(cm, "A") == 1.0, (null_p(cm, "M"), null_p(cm, "A")))
    # --- the stage 1 cache is read for the folds F2 and F4 only ----------------------------------------------------------------------------------------
    import t509_rank_transfer as T9
    keep = T9.cache_load
    try:
        T9.cache_load = lambda sym, source="pool": {"f_01|early|1|2": {"m": {"yearly": 0.1}}, "f_01|ours|3|4": {"m": {"yearly": 0.2}}, "f_01|mid|5|6": {"m": {"yearly": 0.3}},
                                                     "f_02|early|1|2": {"m": None}, "broken": {"m": {"yearly": 1}}}
        s1 = stage1_cells("X")
    finally:
        T9.cache_load = keep
    check(s1 == {"f_01": {"F2": {"yearly": 0.1}, "F4": {"yearly": 0.2}}}, s1)
    # --- the rendering ------------------------------------------------------------------------------------------------------------------------------
    txt = render(cs, ["P1", "P2"], sc)
    check(any(ln.startswith("ПРОИСХОЖДЕНИЕ:") for ln in txt.split("\n")[:8]) and "ПРЕДСКАЗАНИЕ T-553" in txt and "ГРАНИЦА КОРПУСА" in txt and "точный нуль R2" in txt, txt[:300])
    tx2 = render(cf, ["P"], score(cf))
    check("НЕ СУДИТСЯ" in tx2 and "судимых ячеек нет" in tx2, tx2[-400:])                 # a pair without data is said, not dropped
    bad = [hex(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1) if chr(c) in open(os.path.abspath(__file__), encoding="utf-8").read()]
    check(not bad, bad)
    print("t553_judge_e4 self-test: OK (%d checks)" % n_checks)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--pairs", default="", help="comma list; default: the pairs of scripts/t553_stage2.py")
    ap.add_argument("--out", default=OUT_TXT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    import t553_stage2 as S
    pairs = tuple(p for p in a.pairs.split(",") if p) or S.PAIRS
    if a.status:
        print(status(pairs))
        return 0
    if a.run:
        tabs = collect(pairs)
        cells = cells_of(tabs)
        sc = score(cells)
        txt = render(cells, pairs, sc)
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        print(txt)
        print("(записано: %s)" % os.path.relpath(a.out, ROOT))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
