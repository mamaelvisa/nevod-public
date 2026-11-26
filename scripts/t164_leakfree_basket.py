#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-164: is the T-157 triple a PROCEDURE or one hindsight pick?

WHY. T-157 measured the joint capital floor of the family config on four
symbols and named a working basket: AUDNZD+EURCAD+USDCAD, i.e. "drop
GBPUSD". That basket was chosen by looking at the very windows it was then
scored on. Such a choice cannot be credited to a method - it may be one
realisation. This instrument replaces the hindsight pick with a RULE that is
computable from the past alone, applies it walk-forward, and scores every
composition on the SAME windows.

THE RULE, fixed before the run ("floor hog + negative carry"). Windows are
sorted by start date; the first WARMUP windows hold the FULL universe (a
floor is a statistic OF A SAMPLE and there is none yet). At the start of
window k the only admissible evidence is windows whose END is at or before
the START of window k - the same temporal test t033_family_pool.py uses for
its leak-free family (is_end <= start). Over those past windows:

    F_s  = individual floor of symbol s (floor_block, so50)
    P_s  = sum of net_profit_liquidation of symbol s
    drop s  if  F_s / sum_u F_u > TAU_MULT / |U|      (floor hog)
            or  P_s <= 0                              (negative carry)

TAU_MULT = 1.5, i.e. "carries more than one and a half equal shares of the
portfolio's capital". It is a principle, not a fitted number. If the rule
empties the basket, the single symbol with the best P_s / F_s survives.

WHAT IS COMPARED, all on one and the same window sample: the full universe,
the fixed hindsight basket, the leak-free walk-forward basket, and a single
leg as the one-legged base. Judged by sign over windows, by the worst
window, and by income per dollar of the JOINT floor - never by a sum (the
excursion tail index of this class is near 1.35, so a sum is one window's
opinion). Every table carries the trade count.

The joint-floor arithmetic is NOT re-typed here: curves, calendar alignment
and floor_block come from scripts/t157_joint_floor.py, so the two tasks
cannot silently disagree about what a floor is.

    python -X utf8 scripts/t164_leakfree_basket.py --self-test
    python -X utf8 scripts/t164_leakfree_basket.py --judge
    python -X utf8 scripts/t164_leakfree_basket.py --judge --warmup 2
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t157_joint_floor as T157                                 # noqa: E402

TAU_MULT = 1.5          # a leg may carry up to 1.5 equal shares of the floor
WARMUP = 3              # windows judged with the FULL universe (no past yet)
HINDSIGHT = ("AUDNZD", "EURCAD", "USDCAD")      # T-157's pick, by hindsight
SOLO_BASE = "EURCAD"                            # the one-legged base


# ------------------------------------------------------------------ select --

def past_windows(windows, k):
    """Windows admissible at the START of windows[k]: end <= start of k.

    The temporal test, not the index test. Contiguous quarters make the two
    coincide, but a gapped or overlapping schedule would not, and the index
    version would then leak a window that had not finished yet.
    """
    start = windows[k][0]
    return [w for w in windows[:k] if w[1] <= start]


def symbol_stats(universe, legs, past):
    """{symbol: (floor, income, windows_seen)} over the PAST windows only.

    A symbol with no past leg is absent from the result: at that moment it
    cannot be judged, and an unjudgeable leg is not selectable. That is the
    honest ex ante behaviour, not a defect.
    """
    from wf_floor_oos import floor_block
    out = {}
    for s in universe:
        rs = [legs[(s, w)] for w in past if (s, w) in legs]
        if not rs:
            continue
        b = floor_block(rs)
        if b is None:
            continue
        out[s] = (b[3], sum(float(r["net_profit_liquidation"]) for r in rs),
                  len(rs))
    return out


def select_basket(universe, legs, past, tau_mult=TAU_MULT, rule="both"):
    """(basket, reasons) - the rule above, and why each symbol left.

    Reads legs ONLY at the (symbol, window) keys listed in `past`. That is
    what makes the leak-freedom testable: hand this function a legs dict
    with the evaluated window present or absent and the answer is the same
    object (self-test 3).

    `rule` selects which half fires: "both" is the PRE-REGISTERED rule and
    the only one the verdict is read off; "hog" and "carry" exist to say
    afterwards which half did the work, and are decomposition, not a second
    chance at the answer.
    """
    universe = tuple(sorted(universe))
    if not past:
        return universe, {s: "прогрев" for s in universe}
    stats = symbol_stats(universe, legs, past)
    if not stats:
        return universe, {s: "прогрев" for s in universe}
    total = sum(f for f, _p, _n in stats.values())
    tau = tau_mult / len(universe)
    keep, why = [], {}
    for s in universe:
        if s not in stats:
            why[s] = "нет прошлого"
            continue
        f, p, _n = stats[s]
        share = (f / total) if total else 0.0
        if share > tau and rule in ("both", "hog"):
            why[s] = f"пожиратель пола {share:.2f} > {tau:.2f}"
        elif p <= 0 and rule in ("both", "carry"):
            why[s] = f"вынос {p:+,.0f} <= 0"
        else:
            why[s] = f"взят (доля {share:.2f}, вынос {p:+,.0f})"
            keep.append(s)
    if not keep:
        best = max(stats, key=lambda s: (stats[s][1] / stats[s][0]
                                         if stats[s][0] else -1e18))
        keep = [best]
        why[best] += " -> но корзина пуста, оставлен лучший по вынос/пол"
    return tuple(sorted(keep)), why


# ------------------------------------------------------------------- score --

def strategy_rows(chooser, windows, eval_idx, legs, curves,
                  min_overlap=T157.MIN_OVERLAP):
    """Per-window joint rows of a strategy whose basket may change by window.

    The floor over these rows is exactly the capital the strategy would have
    demanded: the worst floating hour of whatever basket was live at the
    time, and the peak margin of same.
    """
    rows, comps = [], []
    for k in eval_idx:
        w = windows[k]
        basket = tuple(s for s in chooser(k) if (s, w) in curves)
        if not basket:
            raise RuntimeError(f"пустая корзина на окне {w[0]}")
        r = T157.basket_rows(basket, [w], legs, curves, min_overlap)[0]
        r["basket"] = basket
        rows.append(r)
        comps.append((w, basket))
    return rows, comps


def score(rows):
    """(floor, income, income/floor, trades, green windows, worst window)."""
    from wf_floor_oos import floor_block
    b = floor_block(rows)
    if b is None:
        return None
    total, fmin, marg, floor, per, _est = b
    trades, pos, worst = T157.sign_stats(rows)
    return {"floor": floor, "fmin": fmin, "margin": marg, "income": total,
            "per_floor": per, "trades": trades, "green": pos,
            "windows": len(rows), "worst": worst}


def line(name, sc, extra=""):
    return (f"{name:<34}{sc['trades']:>8,}{sc['income']:>11,.0f}"
            f"{str(sc['green']) + '/' + str(sc['windows']):>8}"
            f"{sc['worst']:>11,.0f}{sc['floor']:>11,.0f}"
            f"{sc['per_floor']:>12.2f}{extra}")


HEAD = (f"{'состав':<34}{'сделок':>8}{'доход':>11}{'окон+':>8}"
        f"{'худш.окно':>11}{'ПОЛ':>11}{'доход/пол':>12}")


# ------------------------------------------------------------------- judge --

def judge(symbols=(), warmup=WARMUP, tau_mult=TAU_MULT,
          min_overlap=T157.MIN_OVERLAP, rule="both",
          sensitivity=False) -> int:
    legs, curves = T157.load_legs(symbols)
    if not legs:
        print("ОТКАЗ СУДИТЬ: ног с кривыми нет - сначала t157_joint_floor --run")
        return 2
    universe = tuple(sorted({s for (s, _w) in legs}))
    windows = sorted({w for (_s, w) in legs
                      if all((u, w) in legs for u in universe)})
    if len(windows) <= warmup:
        print(f"ОТКАЗ СУДИТЬ: полных окон {len(windows)} <= прогрева {warmup}")
        return 2
    eval_idx = list(range(warmup, len(windows)))

    print(f"\nT-164 ЧЕСТНЫЙ ОТБОР НОГ: правило против выбора задним числом")
    print(f"вселенная {len(universe)} ({', '.join(universe)}); полных окон "
          f"{len(windows)}; прогрев {warmup}; судимых окон {len(eval_idx)} "
          f"({windows[warmup][0]}..{windows[-1][1]})")
    print(f"правило: выбросить ногу, если её доля в СУММЕ полов прошлого > "
          f"{tau_mult}/{len(universe)} = {tau_mult / len(universe):.3f}, "
          f"или её вынос net_liq по прошлому <= 0;")
    print(f"         прошлое окна k = окна с концом <= начала k "
          f"(тот же временной тест, что --leak-free в t033_family_pool)")

    # -- what the rule decided, window by window ---------------------------
    print("\n-- РЕШЕНИЯ ПРАВИЛА ПО ОКНАМ (только по прошлому) --")
    print(f"{'окно с':<12}{'прошлых':>8}{'состав':<36}{'выброшены и почему'}")
    decisions = {}
    for k in eval_idx:
        past = past_windows(windows, k)
        basket, why = select_basket(universe, legs, past, tau_mult, rule)
        decisions[k] = basket
        dropped = "; ".join(f"{s}: {why[s]}" for s in universe
                            if s not in basket)
        print(f"{windows[k][0]:<12}{len(past):>8}  {'+'.join(basket):<34}"
              f"{dropped}")
    freq = {s: sum(1 for k in eval_idx if s in decisions[k]) for s in universe}
    print("  частота попадания в состав: "
          + ", ".join(f"{s} {freq[s]}/{len(eval_idx)}"
                      for s in sorted(freq, key=lambda x: -freq[x])))

    # -- four compositions on ONE window sample ----------------------------
    hind = tuple(s for s in HINDSIGHT if s in universe)
    solo = SOLO_BASE if SOLO_BASE in universe else universe[0]
    arms = [("полная вселенная N=" + str(len(universe)), lambda k: universe),
            ("тройка задним числом (T-157)", lambda k: hind),
            ("LEAK-FREE по правилу", lambda k: decisions[k]),
            (f"одна нога {solo}", lambda k: (solo,))]
    print("\n-- ЧЕТЫРЕ СОСТАВА НА ОДНИХ И ТЕХ ЖЕ ОКНАХ --")
    print("   (пол каждого состава - свой, посчитан на этой же выборке окон;")
    print("    ловушка Т-024: чужие полы не подставляются)")
    print(HEAD)
    scores = {}
    for name, fn in arms:
        rows, _c = strategy_rows(fn, windows, eval_idx, legs, curves,
                                 min_overlap)
        sc = score(rows)
        if sc is None:
            print(f"{name:<34}  ПОЛ НЕ СЧИТАЕТСЯ")
            continue
        scores[name] = (sc, rows)
        print(line(name, sc))

    # -- per-window sign, the axis the verdict rides on --------------------
    print("\n-- ПО ОКНАМ: net_liq каждого состава (знак, не сумма) --")
    hdr = f"{'окно с':<12}"
    for name in scores:
        hdr += f"{name[:16]:>18}"
    print(hdr + f"{'состав leak-free':>26}")
    for i, k in enumerate(eval_idx):
        s = f"{windows[k][0]:<12}"
        for name in scores:
            s += f"{scores[name][1][i]['net_profit_liquidation']:>18,.0f}"
        print(s + f"{'+'.join(decisions[k]):>26}")
    print(f"{'сделок':<12}" + "".join(
        f"{sum(r['trades'] for r in scores[n][1]):>18,}" for n in scores))

    # -- verdict by number -------------------------------------------------
    print("\n-- ВЕРДИКТ ЧИСЛОМ --")
    lf = scores.get("LEAK-FREE по правилу")
    hd = scores.get("тройка задним числом (T-157)")
    fu = scores.get("полная вселенная N=" + str(len(universe)))
    if lf and hd and fu:
        a, b, c = lf[0]["per_floor"], hd[0]["per_floor"], fu[0]["per_floor"]
        print(f"  доход на доллар совместного пола: leak-free {a:.2f}, "
              f"тройка задним числом {b:.2f}, полная вселенная {c:.2f}")
        gap = (a / b - 1.0) * 100.0 if b else float("nan")
        print(f"  отставание leak-free от выбора задним числом: {gap:+.1f} "
              f"процента ({a:.2f} против {b:.2f})")
        edge = (a / c - 1.0) * 100.0 if c else float("nan")
        print(f"  преимущество leak-free над полной вселенной: {edge:+.1f} "
              f"процента ({a:.2f} против {c:.2f})")
        print(f"  зелёных окон: leak-free {lf[0]['green']}/"
              f"{lf[0]['windows']}, тройка {hd[0]['green']}/"
              f"{hd[0]['windows']}, вселенная {fu[0]['green']}/"
              f"{fu[0]['windows']}")
        print(f"  худшее окно: leak-free {lf[0]['worst']:,.0f}, тройка "
              f"{hd[0]['worst']:,.0f}, вселенная {fu[0]['worst']:,.0f}")
        print(f"  сделок: leak-free {lf[0]['trades']:,}, тройка "
              f"{hd[0]['trades']:,}, вселенная {fu[0]['trades']:,}")
        same = sum(1 for k in eval_idx if decisions[k] == hind)
        print(f"  правило воспроизвело состав задним числом в {same}/"
              f"{len(eval_idx)} окнах")
        # ПАРНАЯ КОЛОНКА - ВЕРДИКТ, а доход/пол - справка (правило CLAUDE.md).
        # Без неё сводка читается как победа там, где деньги проиграны: 03.09
        # на 14 символах leak-free дал 1.99 против 1.70 у полной вселенной и
        # выглядел выигравшим, а по ОКНАМ проиграл деньгами 5 из 5. Весь
        # перевес сидит в ЗНАМЕНАТЕЛЕ (пол 8,307 против 17,070), то есть это
        # рычаг КАПИТАЛА, а не дохода.
        won = sum(1 for i in range(len(eval_idx))
                  if lf[1][i]["net_profit_liquidation"]
                  > fu[1][i]["net_profit_liquidation"])
        tied = sum(1 for i in range(len(eval_idx))
                   if lf[1][i]["net_profit_liquidation"]
                   == fu[1][i]["net_profit_liquidation"])
        lost = len(eval_idx) - won - tied
        print(f"  ПАРНО ПО ОКНАМ, деньгами против полной вселенной: "
              f"выиграл {won}, проиграл {lost}, ничья {tied} из {len(eval_idx)}")
        num = (lf[0]["income"] / fu[0]["income"] - 1.0) * 100.0 if fu[0].get("income") else float("nan")
        den = (lf[0]["floor"] / fu[0]["floor"] - 1.0) * 100.0 if fu[0].get("floor") else float("nan")
        print(f"  РАЗЛОЖЕНИЕ доход/пол: числитель (доход) {num:+.0f} процентов, "
              f"знаменатель (пол) {den:+.0f} процентов - "
              f"{'рычаг КАПИТАЛА' if den < num else 'рычаг ДОХОДА'}")
        verdict = ("ПЕРЕЖИВАЕТ" if won > lost else "НЕ ПЕРЕЖИВАЕТ")
        print(f"  ВЫБОР {verdict} ПО ДЕНЬГАМ (парно): leak-free "
              f"{'обгоняет' if won > lost else 'не обгоняет'} полную вселенную "
              f"в {won} окнах из {len(eval_idx)}")
        print(f"  СПРАВОЧНО (не вердикт): по доходу на доллар пола leak-free "
              f"{'выше' if a > c else 'ниже'} - {a:.2f} против {c:.2f}")

    if sensitivity:
        sensitivity_block(universe, windows, legs, curves, min_overlap,
                          warmup, tau_mult)

    print("\nОГОВОРКИ, читать вместе с числами:")
    print("  * ноги считались КАЖДАЯ НА СВОЁМ счёте; сумма кривых - лишь")
    print("    приближение общего счёта, в стрессе реальность хуже оценки.")
    print("  * судимых окон мало; знак по окнам и худшее окно тут весомее")
    print("    любой суммы, а сама сумма ничего не доказывает.")
    print("  * правило видит только ноги, посчитанные ЭТИМ прибором; символ")
    print("    без прошлой ноги не выбирается, а не считается хорошим.")
    return 0


def sensitivity_block(universe, windows, legs, curves, min_overlap,
                      warmup0, tau0):
    """POST-HOC, and labelled as such: which knob, and which half of the rule.

    The verdict above is read off the pre-registered settings alone. This
    block exists so that "the answer holds only at one threshold" cannot
    hide - a rule that survives only at its own tau is a fitted number
    wearing a principle's clothes.
    """
    print("\n-- УСТОЙЧИВОСТЬ ПРАВИЛА (ПОСЛЕ ФАКТА, не вердикт) --")
    print("   вердикт читается ТОЛЬКО по предрегистрации: прогрев "
          f"{warmup0}, tau_mult {tau0}, обе половины правила")
    print(f"{'настройка':<28}{'окон':>6}{'сделок':>8}{'доход':>11}"
          f"{'окон+':>8}{'худш.окно':>11}{'ПОЛ':>11}{'доход/пол':>12}")
    variants = []
    for w in (2, 3, 4):
        variants.append((f"прогрев {w}", w, tau0, "both"))
    for t in (1.25, 1.5, 2.0):
        variants.append((f"tau_mult {t}", warmup0, t, "both"))
    for r, nm in (("hog", "только пожиратель пола"),
                  ("carry", "только вынос")):
        variants.append((nm, warmup0, tau0, r))
    for name, w, t, r in variants:
        if len(windows) <= w:
            continue
        idx = list(range(w, len(windows)))
        dec = {k: select_basket(universe, legs,
                                past_windows(windows, k), t, r)[0]
               for k in idx}
        rows, _c = strategy_rows(lambda k: dec[k], windows, idx, legs,
                                 curves, min_overlap)
        sc = score(rows)
        if sc is None:
            continue
        print(f"{name:<28}{len(idx):>6}{sc['trades']:>8,}{sc['income']:>11,.0f}"
              f"{str(sc['green']) + '/' + str(sc['windows']):>8}"
              f"{sc['worst']:>11,.0f}{sc['floor']:>11,.0f}"
              f"{sc['per_floor']:>12.2f}")


# --------------------------------------------------------------- self-test --

def _leg(sym, w, net, floating, margin=0.0, trades=10):
    return {"symbol": sym, "window": [w[0], w[1]],
            "net_profit_liquidation": float(net), "trades": trades,
            "worst_floating": float(floating), "margin_peak": float(margin)}


def self_test() -> int:
    W = [("w0", "w1"), ("w1", "w2"), ("w2", "w3"), ("w3", "w4")]

    # 1. the temporal test, not the index test: a window that has NOT ended
    #    by the start of k is not past, even though its index is smaller
    assert past_windows(W, 2) == [W[0], W[1]], past_windows(W, 2)
    assert past_windows(W, 0) == []
    OV = [("a", "d"), ("b", "c"), ("c", "e")]     # overlapping schedule
    assert past_windows(OV, 2) == [OV[1]], past_windows(OV, 2)   # ("a","d")
    #    ends AFTER "c" starts and is therefore refused - the index version
    #    would have taken it and leaked

    # 2. the two drop conditions, on hand numbers
    #    HOG: floor (|-800| + 0) * 1.25 = 1000 against SMALL (|-80|) * 1.25
    #    = 100 each for three others -> share 1000/1300 = 0.77 > 1.5/4 = 0.375
    U = ("HOG", "A", "B", "C")
    legs = {}
    for w in W[:2]:
        legs[("HOG", w)] = _leg("HOG", w, +500.0, -800.0)
        for s in ("A", "B", "C"):
            legs[(s, w)] = _leg(s, w, +50.0, -80.0)
    basket, why = select_basket(U, legs, W[:2])
    assert basket == ("A", "B", "C"), (basket, why)
    assert "пожиратель" in why["HOG"], why

    #    NEGATIVE CARRY: same floors, but B lost money in the past
    legs2 = dict(legs)
    for w in W[:2]:
        legs2[("B", w)] = _leg("B", w, -10.0, -80.0)
    basket2, why2 = select_basket(U, legs2, W[:2])
    assert basket2 == ("A", "C"), (basket2, why2)
    assert "вынос" in why2["B"], why2

    #    the post-hoc decomposition switches exactly one half off each time
    assert select_basket(U, legs2, W[:2], rule="hog")[0] == ("A", "B", "C")
    assert select_basket(U, legs2, W[:2], rule="carry")[0] == ("A", "C", "HOG")

    #    never empty: everyone negative -> the best carry/floor survives.
    #    Note the fallback is carry PER DOLLAR OF FLOOR, so a hog that lost
    #    little is beaten by a small leg that lost less per dollar: HOG
    #    -1,800 / 1,000 = -1.80 against C -160 / 100 = -1.60.
    legs3 = {}
    for w in W[:2]:
        legs3[("HOG", w)] = _leg("HOG", w, -900.0, -800.0)
        for i, s in enumerate(("A", "B", "C")):
            legs3[(s, w)] = _leg(s, w, -100.0 + 10.0 * i, -80.0)
    b3, why3 = select_basket(U, legs3, W[:2])
    assert b3 == ("C",), (b3, why3)      # -80 per window / floor 100 is best

    # 3. THE LEAK TEST - the mechanism this whole task exists for.
    #    Symbol A is impeccable in the past and catastrophic exactly in the
    #    evaluated window. The composition chosen FOR that window must be
    #    bit-identical whether or not that window's rows are in the input;
    #    and the SAME rule must drop A at the NEXT window, once it is past.
    k = 2
    U3 = ("A", "B", "C")
    blind = {}
    for w in W[:2]:
        for s in U3:
            blind[(s, w)] = _leg(s, w, +50.0, -80.0)
    seen = dict(blind)
    for s in U3:                             # the evaluated window, k = 2
        seen[(s, W[k])] = _leg(s, W[k], +5.0, -9.0)
    seen[("A", W[k])] = _leg("A", W[k], -9_000.0, -50_000.0)
    b_seen, _ = select_basket(U3, seen, past_windows(W, k))
    b_blind, _ = select_basket(U3, blind, past_windows(W, k))
    assert b_seen == b_blind == ("A", "B", "C"), (b_seen, b_blind)
    #    ... and now that the disaster IS past, the rule reacts to it
    b_next, why_next = select_basket(U3, seen, past_windows(W, k + 1))
    assert b_next == ("B", "C"), (b_next, why_next)
    assert "пожиратель" in why_next["A"], why_next

    # 4. a strategy whose basket CHANGES by window: floor over the rows is
    #    the worst hour of whatever was live, not of a fixed basket
    hours = [0, 3600, 7200]
    curves, legs4 = {}, {}
    for i, w in enumerate(W[:2]):
        # X is calm; Y is deep, and it is only live in the second window
        curves[("X", w)] = {"hour_epoch": hours,
                            "floating": [-10.0, -10.0, 0.0],
                            "margin": [4.0, 4.0, 0.0]}
        curves[("Y", w)] = {"hour_epoch": hours,
                            "floating": [0.0, -100.0, 0.0],
                            "margin": [0.0, 40.0, 0.0]}
        legs4[("X", w)] = _leg("X", w, +30.0, -10.0, 4.0, trades=7)
        legs4[("Y", w)] = _leg("Y", w, +80.0, -100.0, 40.0, trades=11)
    plan = {0: ("X",), 1: ("X", "Y")}
    rows, comps = strategy_rows(lambda k: plan[k], W[:2], [0, 1],
                                legs4, curves)
    assert comps == [(W[0], ("X",)), (W[1], ("X", "Y"))], comps
    assert rows[0]["worst_floating"] == -10.0, rows[0]
    assert rows[1]["worst_floating"] == -110.0, rows[1]   # summed in the hour
    assert rows[1]["trades"] == 18, rows[1]
    sc = score(rows)
    # floor = (110 + 0.5 * 44) * 1.25 = 165; income 30 + 110 = 140
    assert abs(sc["floor"] - 165.0) < 1e-9, sc["floor"]
    assert abs(sc["income"] - 140.0) < 1e-9, sc["income"]
    assert sc["trades"] == 25 and sc["green"] == 2, sc
    assert abs(sc["per_floor"] - 140.0 / 165.0) < 1e-9, sc["per_floor"]

    # 5. an empty basket is a refusal, never a silent zero row
    try:
        strategy_rows(lambda k: (), W[:1], [0], legs4, curves)
        raise AssertionError("пустая корзина обязана отказать")
    except RuntimeError:
        pass

    print("самопроверка t164_leakfree_basket: OK (временной тест прошлого "
          "отвергает незакрытое окно; пожиратель пола 0.77 > 0.375 и "
          "отрицательный вынос выбрасываются, пустой корзины не бывает; "
          "ЛЕАК-ТЕСТ: состав окна k совпал при видимом и скрытом окне k "
          "(A+B+C), а на окне k+1 катастрофа уже видна и A выброшен; "
          "меняющаяся корзина даёт пол 165.0 при доходе 140.0, сделок 25)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--symbols", nargs="*", default=[])
    ap.add_argument("--warmup", type=int, default=WARMUP)
    ap.add_argument("--tau-mult", type=float, default=TAU_MULT)
    ap.add_argument("--min-overlap", type=float, default=T157.MIN_OVERLAP)
    ap.add_argument("--rule", choices=("both", "hog", "carry"), default="both")
    ap.add_argument("--sensitivity", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.judge:
        return judge(tuple(a.symbols), a.warmup, a.tau_mult, a.min_overlap,
                     a.rule, a.sensitivity)
    ap.error("нужен --judge или --self-test")


if __name__ == "__main__":
    sys.exit(main())
