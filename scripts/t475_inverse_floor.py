# -*- coding: utf-8 -*-
"""T-475: a leg's lot inversely proportional to its OWN floor - a weighting rule, not an optimum.

WHY (operator 27.09): "у некоторых пар в корзине пол меньше, чем у других - технически они
работают на завышенном для себя депозите. Что если для них поднять лот?" T-400 (21.09) measured
the OPTIMUM of the leg weights (a linear program): +50.0% and +201.6% to income per floor in sample,
+14.8% and -4.9% on the other half, and random weights beat it 134 and 312 times of 400 - the
optimum sits on its own half's worst common hour. A RULE that weights a leg by 1 / its own floor
never sees the common worst hour at all; its only input is a leg's own floor, and deposits transfer
between halves (rho +0.835, T-450). This instrument asks whether that is enough.

YARDSTICK - T-400's to the letter (t400_leg_weights.build_matrix / eval_weights over the legs of
t399_gross_summary: hourly floating and margin of the paid passports, basket floor = 1.25 x (worst
floating of the sum + half the peak margin), income by calendar revaluation), halves split at the
middle month. Weight x hourly curve approximates a run with lot x weight (T-328: 0.5% income and 1.3%
floor error per doubling), so the band is T-400's [0, 3].

RULE: w_i = 1 / floor_i (the leg alone, on the SELECTION half), scaled so the largest weight is 3.
Next to it the same rule in whole lot multiples x1..x3 - what a demo bot at 0.01-0.02 lots carries.
PRE-CHECK (CLAUDE.md ranking rule): does a leg's own floor transfer between halves (rank_signal).
JUDGEMENT on the OTHER half, both directions: against equal weights (pairwise, income and floor
apart), 400 random weight vectors in the band, and T-400's optimum; for the mother's basket, all
legs, and 300 random baskets of 6 legs.

    python -X utf8 scripts/t475_inverse_floor.py
    python -X utf8 scripts/t475_inverse_floor.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T475_inverse_floor.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T475_inverse_floor.json")
MOTHER_JSON = os.path.join(ROOT, "docs", "reports", "T450_mother_basket.piggy.json")
WMAX = 3.0
PERMS = 400
BASKETS, BASKET_SIZE = 300, 6
TIE = 0.05
SEED = 20260927


def rule_weights(np, Fs, Ms, inc_s, subset, wmax=WMAX):
    """1 / own floor on the selection half for the legs of `subset`, largest scaled to wmax."""
    import t400_leg_weights as T4
    n = Fs.shape[0]
    w = np.zeros(n)
    for i in subset:
        e = np.zeros(n)
        e[i] = 1.0
        fl = T4.eval_weights(e, Fs, Ms, inc_s)[1]
        w[i] = 1.0 / fl if fl > 0 else 0.0
    top = float(w.max()) if w.size else 0.0
    return w * (wmax / top) if top > 0 else w


def whole_multiples(np, w, subset, wmax=WMAX):
    """The rule in whole lot multiples: the lightest leg of the basket at x1, others rounded, x1..x3."""
    out = np.zeros_like(w)
    nz = [w[i] for i in subset if w[i] > 0]
    if not nz:
        return out
    lo = min(nz)
    for i in subset:
        if w[i] > 0:
            out[i] = float(min(wmax, max(1.0, round(w[i] / lo))))
    return out


def verdict(a, b) -> str:
    """Pairwise by income per floor with a 5% tie band."""
    ra, rb = a[2], b[2]
    if ra != ra or rb != rb:
        return "НЕТ ДАННЫХ"
    if ra > rb + TIE * abs(rb):
        return "ВЫИГРАЛО"
    if ra < rb - TIE * abs(rb):
        return "ПРОИГРАЛО"
    return "НИЧЬЯ"


def judge_subset(np, name, subset, Fs, Ms, inc_s, Fj, Mj, inc_j, seed):
    import t400_leg_weights as T4
    n = Fs.shape[0]
    one = np.zeros(n)
    one[list(subset)] = 1.0
    w = rule_weights(np, Fs, Ms, inc_s, subset)
    wi = whole_multiples(np, w, subset)
    r_rule, r_int, r_one = (T4.eval_weights(x, Fj, Mj, inc_j) for x in (w, wi, one))
    # T-400's optimum restricted to the same legs, for reference
    opt = None
    idx = list(subset)
    wo = T4.solve_weights(Fs[idx], Ms[idx], inc_s[idx])
    if wo is not None:
        full = np.zeros(n)
        full[idx] = T4.round_to_lots(wo)
        opt = T4.eval_weights(full, Fj, Mj, inc_j)
    rng = random.Random(seed)
    beat = tot = 0
    for _ in range(PERMS):
        x = np.zeros(n)
        for i in subset:
            x[i] = rng.uniform(0.0, WMAX)
        d = T4.eval_weights(x, Fj, Mj, inc_j)[2]
        if d == d:
            tot += 1
            beat += d >= r_rule[2]
    return {"name": name, "weights": {int(i): float(w[i]) for i in subset},
            "multiples": {int(i): float(wi[i]) for i in subset},
            "rule": r_rule, "rule_int": r_int, "equal": r_one, "optimum": opt,
            "random_beat": beat, "random_n": tot,
            "vs_equal": verdict(r_rule, r_one), "int_vs_equal": verdict(r_int, r_one)}


def run() -> tuple:
    import numpy as np
    import costbook
    import rank_signal as RS
    import t399_gross_summary as G
    import t400_leg_weights as T4
    legs, cards, head = G.load_legs(verbose=False)
    book, window, deposit, _notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    months = sorted({k for l in legs for k in l["monthly"]})
    mid = G.month_epoch(months[len(months) // 2])
    lo_all, hi_all = G.month_epoch(months[0]), G.month_epoch(months[-1]) + 1
    hours, F, M, sel = T4.build_matrix(legs, names)
    inc_month = np.array([[l["monthly"].get(k, 0.0) for k in months] for l in sel])
    syms = [l["symbol"] for l in sel]
    cycles = {l["symbol"]: len(l.get("cycles") or []) for l in sel}

    def inc_slice(lo, hi):
        keep = [i for i, k in enumerate(months) if lo <= G.month_epoch(k) < hi]
        return inc_month[:, keep].sum(axis=1)

    halves = {"A": (lo_all, mid), "B": (mid, hi_all)}
    mats = {h: T4.slice_matrix(hours, F, M, lo, hi) + (inc_slice(lo, hi),) for h, (lo, hi) in halves.items()}
    # PRE-CHECK: a leg's own floor, half A against half B
    own = {}
    for h, (_hs, Fh, Mh, inc_h) in mats.items():
        vals = []
        for i in range(len(sel)):
            e = np.zeros(len(sel))
            e[i] = 1.0
            vals.append(T4.eval_weights(e, Fh, Mh, inc_h)[1])
        own[h] = vals
    pre = RS.signal(own["A"], own["B"], "собственный пол ноги, A против B")
    mother = [syms.index(s) for s in json.load(io.open(MOTHER_JSON, encoding="utf-8"))["chosen"] if s in syms]
    comps = [("корзина матери", mother), ("все %d ног" % len(sel), list(range(len(sel))))]
    res = {"pre": pre, "own": own, "syms": syms, "fixed": {}, "random": {}, "book": book,
           "window": list(window), "deposit": deposit, "cycles": cycles}
    for sel_h, jud_h in (("A", "B"), ("B", "A")):
        _hs, Fs, Ms, inc_s = mats[sel_h]
        _hj, Fj, Mj, inc_j = mats[jud_h]
        tag = "%s -> %s" % (sel_h, jud_h)
        res["fixed"][tag] = [judge_subset(np, nm, sub, Fs, Ms, inc_s, Fj, Mj, inc_j, SEED + k)
                             for k, (nm, sub) in enumerate(comps)]
        rng = random.Random(SEED + (1 if sel_h == "A" else 2))
        tally = {"ВЫИГРАЛО": 0, "НИЧЬЯ": 0, "ПРОИГРАЛО": 0, "НЕТ ДАННЫХ": 0}
        tally_int = dict(tally)
        gains = []
        for b in range(BASKETS):
            sub = rng.sample(range(len(sel)), BASKET_SIZE)
            one = np.zeros(len(sel))
            one[sub] = 1.0
            w = rule_weights(np, Fs, Ms, inc_s, sub)
            wi = whole_multiples(np, w, sub)
            r, ri, e = (T4.eval_weights(x, Fj, Mj, inc_j) for x in (w, wi, one))
            tally[verdict(r, e)] += 1
            tally_int[verdict(ri, e)] += 1
            if r[2] == r[2] and e[2] == e[2] and e[2]:
                gains.append(100.0 * (r[2] / e[2] - 1.0))
        gains.sort()
        res["random"][tag] = {"tally": tally, "tally_int": tally_int,
                              "median_gain_pct": gains[len(gains) // 2] if gains else None,
                              "p10": gains[len(gains) // 10] if gains else None,
                              "p90": gains[(9 * len(gains)) // 10] if gains else None}
    return res, cards


def render(res: dict, cards) -> list:
    """table:ok - rows are WEIGHT VECTORS of one basket on one half, not arms of a run: the pairwise
    count is the rule against equal weights per composition and direction, printed with income and
    floor apart; trades do not change with weights (the same cycles at other lots), so the cycle
    count of the composition is printed once."""
    import costbook
    from provenance import stamp
    syms = res["syms"]
    L = ["T-475: ЛОТ НОГИ ОБРАТНО ЕЁ СОБСТВЕННОМУ ПОЛУ - ПРАВИЛО ВЕСОВ ВМЕСТО ОПТИМУМА",
         stamp(profile="платная книга, паспорта с часовыми кривыми (t399)", window="%s..%s" % tuple(res["window"]),
               units={"деньги": "USD", "депозит паспорта": int(res["deposit"]), "вес": "множитель к лоту паспорта"},
               source="мерка T-400: t400_leg_weights.eval_weights по кривым t399_gross_summary"),
         costbook.header_line(cards), ""]
    pre = res["pre"]
    L += ["ПРЕДПРОВЕРКА (правило ранжирования): переносится ли собственный пол ноги с половины A на B:",
          "  rho %s, дрейф к разбросу %s - %s" % (
              "%+.2f" % pre["rho"] if pre.get("rho") is not None else "-",
              "%.2f" % pre["ratio"] if pre.get("ratio") is not None else "-", pre.get("verdict")), ""]
    for tag, rows in res["fixed"].items():
        L.append("ОТБОР ВЕСОВ НА ПОЛОВИНЕ %s, СУД НА ПОЛОВИНЕ %s:" % tuple(tag.split(" -> ")))
        for r in rows:
            e, u, ui, o = r["equal"], r["rule"], r["rule_int"], r["optimum"]
            ncyc = sum(res["cycles"][syms[i]] for i in r["weights"])
            L.append("  %s (%d ног, циклов за всё окно %d):" % (r["name"], len(r["weights"]), ncyc))
            L.append("     веса правила: %s" % ", ".join("%s %.2f" % (syms[i], w) for i, w in sorted(r["weights"].items(), key=lambda kv: -kv[1])))  # rank:ok - display order
            L.append("     целыми кратными: %s" % ", ".join("%s x%d" % (syms[i], int(w)) for i, w in sorted(r["multiples"].items(), key=lambda kv: -kv[1])))  # rank:ok - display order
            for label, x in (("равные веса", e), ("правило", u), ("правило кратными", ui), ("оптимум T-400", o)):
                if x is None:
                    L.append("     %-18s -" % label)
                    continue
                L.append("     %-18s доход %9.0f  пол %8.0f  на единицу пола %6.3f%s" % (
                    label, x[0], x[1], x[2], "" if x is e else "  (доход %+.1f%%, пол %+.1f%% к равным)" % (
                        100.0 * (x[0] / e[0] - 1.0) if e[0] else 0.0, 100.0 * (x[1] / e[1] - 1.0) if e[1] else 0.0)))
            L.append("     правило против равных: %s; кратными против равных: %s; случайных векторов в полосе [0, 3], "
                     "бьющих правило: %d из %d" % (r["vs_equal"], r["int_vs_equal"], r["random_beat"], r["random_n"]))
        L.append("")
    L.append("СЛУЧАЙНЫЕ КОРЗИНЫ ПО %d НОГ (%d штук), правило против равных весов на чужой половине:" % (BASKET_SIZE, BASKETS))
    for tag, r in res["random"].items():
        t, ti = r["tally"], r["tally_int"]
        L.append("  %s: правило выиграло %d, ничья %d, проиграло %d; кратными: %d / %d / %d; прибавка к доходу на пол: "
                 "медиана %+.1f%%, 10%% %+.1f%%, 90%% %+.1f%%" % (
                     tag, t["ВЫИГРАЛО"], t["НИЧЬЯ"], t["ПРОИГРАЛО"], ti["ВЫИГРАЛО"], ti["НИЧЬЯ"], ti["ПРОИГРАЛО"],
                     r["median_gain_pct"], r["p10"], r["p90"]))
    L += ["", "ЧИТАТЬ ТАК: вес - множитель к лоту паспорта; пол корзины - формула T-400; ничья - в пределах 5%.",
          "Сделок веса не меняют: те же циклы другим лотом. Умножение кривой на вес - приближение прогона",
          "с лотом (T-328: 0.5% по доходу и 1.3% по полу на удвоение)."]
    return L


def self_test() -> int:
    import numpy as np
    import t400_leg_weights as T4
    # two legs: leg 0 has a deep floor, leg 1 a shallow one - the rule must weight leg 1 up
    F = np.array([[-100.0, -10.0, 0.0, -5.0], [0.0, -20.0, -25.0, 0.0]])
    M = np.array([[10.0, 10.0, 10.0, 10.0], [5.0, 5.0, 5.0, 5.0]])
    inc = np.array([50.0, 40.0])
    w = rule_weights(np, F, M, inc, [0, 1])
    f0 = T4.eval_weights(np.array([1.0, 0.0]), F, M, inc)[1]
    f1 = T4.eval_weights(np.array([0.0, 1.0]), F, M, inc)[1]
    assert f0 > f1 and w[1] == WMAX and abs(w[0] - WMAX * f1 / f0) < 1e-9, (w, f0, f1)
    wi = whole_multiples(np, w, [0, 1])
    assert wi[0] == 1.0 and 1.0 <= wi[1] <= WMAX, wi
    assert verdict((1, 1, 1.10), (1, 1, 1.0)) == "ВЫИГРАЛО" and verdict((1, 1, 1.02), (1, 1, 1.0)) == "НИЧЬЯ"
    assert verdict((1, 1, float("nan")), (1, 1, 1.0)) == "НЕТ ДАННЫХ"
    r = judge_subset(np, "t", [0, 1], F, M, inc, F, M, inc, 1)
    assert r["random_n"] == PERMS and set(r["weights"]) == {0, 1}, r
    print("t475 self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(NL)[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res, cards = run()
    lines = render(res, cards)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=NL).write(NL.join(lines) + NL)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print(NL.join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
