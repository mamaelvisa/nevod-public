#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-574: THE PICK BY THE LOWEST FLOOR on the four cells of T-573 (07.10.2026). ZERO engine runs: the caches of the clean-start run and of the stage-1 cards are read.

QUESTION. T-573.1: the order of the yearly ratio does not carry over from 2018-2022 to 2022-2026 (refused in 4 cells of 4), the order by the FLOOR does (permitted in 4 of 4). Does the pick of the LOWEST floor
among the survivors of the gate beat the average of the survivors (R1) on the yearly ratio of the other period?

RULES. Written into docs/tasks.yaml T-574 (the accept and the prediction predict_1007b, 07.10 21:13 and 21:5x) BEFORE this file existed and before any number:
 1. cells: the pair x direction cells of scripts/t573_judge.py (W -> F4 and F4 -> W); the gate of T-573 (income above zero and floor at most 3 x the median floor of ALL candidates, on the SELECTION period
    only; fewer than 8 survivors: NOT JUDGED).
 2. the ranking is measured first: rank_signal of the FLOOR between the periods over the survivors (the set the pick is made from, gate included); a cell where it is not permitted is NOT JUDGED.
 3. the pick: the lowest floor on the selection period (ties: the smallest name).
 4. judged on the other period against R1 = the mean yearly ratio of the survivors there: a WIN when the pick is above R1 by MORE than TIE = 0.01, a LOSS when below by more, otherwise a TIE (a tie is not a
    win: T-573.1 counted a win of 0.0015 and it decided an item of its prediction).
 5. income and floor of the pick against the survivors' means APART, trades against the median of the survivors (the table is paired, decomposed and carries trades).
 6. the exact null: a random pick among the survivors wins a cell with the probability of the share of survivors above R1 + TIE; the tail over the cells is the Poisson-binomial one (t553_judge_e4.pb_tail).
 7. the verdict, decided before the count: the pick by floor WORKS only when it wins ALL 4 cells (the exact null of 4 wins is about 0.07); 3 of 4 is an observation, not a permission; anything less: it adds
    nothing to the averaging, published as negative. The champions are not replaced without the operator's word.

    python -X utf8 scripts/t574_floor_pick.py --run [--no-write]    # judge and print; docs/reports/T574_floor_pick.txt only for a COMPLETE count of both pairs
    python -X utf8 scripts/t574_floor_pick.py --self-test
"""
from __future__ import annotations

import argparse
import os
import re
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t553_judge_e4 as J                                                                      # noqa: E402
import t573_clean_start as C                                                                   # noqa: E402
import t573_judge as TJ                                                                        # noqa: E402

TIE = 0.01
TRADES_LOW = 0.7               # item (b) of the prediction: the pick trades less than this share of the set median
WORKS_WINS = 4                 # the decisive rule: all four cells
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T574_floor_pick.txt")
OUTCOME_WORD = {"win": "ВЫИГРЫШ", "tie": "НИЧЬЯ", "loss": "ПРОИГРЫШ"}
VERDICT = {True: "СБЫЛОСЬ", False: "ПРОМАХ", None: "НЕ СУДИТСЯ"}


def floor_cell(tab: dict, names: list, sel: str, held: str) -> dict:
    """One cell: the gate on `sel`, the pre-check of the floor ranking over the survivors, the pick of the lowest floor, its judgement on `held` against R1 with the tie margin."""
    med = statistics.median([tab[nm][sel]["floor"] for nm in names])
    surv = [nm for nm in names if tab[nm][sel]["income"] > 0 and tab[nm][sel]["floor"] <= TJ.GATE_FLOOR_X * med]
    row = {"sel": sel, "held": held, "n": len(names), "n_gate": len(surv)}
    if len(surv) < TJ.MIN_SET:
        row["skip"] = "после ворот %d кандидатов, меньше %d" % (len(surv), TJ.MIN_SET)
        return row
    sig = TJ.transfer(tab, surv, sel, held)["floor"]
    row["floor_rho"] = sig.get("rho")
    if not sig.get("allowed"):
        row["skip"] = "ранг по полу не разрешён (rho %s)" % (("%+.2f" % sig["rho"]) if sig.get("rho") is not None else "-")
        return row
    pick = min(surv, key=lambda nm: (tab[nm][sel]["floor"], nm))                                   # rank:ok - the pre-check just above permits the floor ranking of this very set; a cell where it does not is not judged
    ys = [tab[nm][held]["yearly"] for nm in surv]
    r1 = sum(ys) / float(len(ys))
    j = J.judge_pick(tab, surv, held, pick)
    diff = j["yearly"] - r1
    row.update({"pick": pick, "pick_floor_sel": tab[pick][sel]["floor"], "r1": r1, "diff": diff, "judge": j,
                "outcome": "win" if diff > TIE else ("loss" if diff < -TIE else "tie"),
                "p_win": sum(1 for y in ys if y > r1 + TIE) / float(len(ys)),
                "income_mean": sum(tab[nm][held]["income"] for nm in surv) / float(len(surv)),
                "floor_mean": sum(tab[nm][held]["floor"] for nm in surv) / float(len(surv))})
    return row


def cells_of(tabs: dict) -> list:
    out = []
    for sym, tab in tabs.items():
        names = TJ.pool(tab)
        if len(names) < TJ.MIN_SET:
            out.append({"leg": sym, "sel": "-", "held": "-", "skip": "полных кандидатов %d, меньше %d" % (len(names), TJ.MIN_SET)})
            continue
        for sel, held in (("W", "F4"), ("F4", "W")):
            row = floor_cell(tab, names, sel, held)
            row["leg"] = sym
            out.append(row)
    return out


def judged(cells: list) -> list:
    return [c for c in cells if "pick" in c]


def score(cells: list) -> dict:
    """The prediction predict_1007b against the numbers (every item True | False | None - NOT JUDGED), the exact null, the verdict of the decisive rule."""
    cs = judged(cells)
    full = len(cs) == WORKS_WINS
    wins = sum(1 for c in cs if c["outcome"] == "win")
    ties = sum(1 for c in cs if c["outcome"] == "tie")
    losses = sum(1 for c in cs if c["outcome"] == "loss")
    low = sum(1 for c in cs if c["judge"].get("trades_ratio") is not None and c["judge"]["trades_ratio"] < TRADES_LOW)
    gb = [c for c in cs if c["leg"] == "GBPCHF"]
    a = (wins <= 2) if full else None
    b = (low >= 3) if full else None
    c_ = any(c["judge"]["yearly"] <= 0 for c in gb) if gb else None
    g = (wins < WORKS_WINS) if full else None
    items = [("(а) выбор по наименьшему полу бьёт R1 не более чем в 2 из 4 ячеек (65%)", a, "выигрышей %d, ничьих %d, проигрышей %d из %d судимых" % (wins, ties, losses, len(cs))),
             ("(б) сделок у выбора меньше %.1f медианы набора не менее чем в 3 ячейках из 4 (80%%)" % TRADES_LOW, b, "в %d из %d" % (low, len(cs))),
             ("(в) хотя бы в одной из ячеек GBPCHF годовое отношение выбора на судящем периоде не выше нуля (50%)", c_,
              "; ".join("%s -> %s %+.3f" % (c["sel"], c["held"], c["judge"]["yearly"]) for c in gb) or "ячеек GBPCHF нет"),
             ("(г) решающее правило (все 4 ячейки выиграны) не выполнится (95%)", g, "выиграно %d из %d" % (wins, len(cs)))]
    killed = None if (a is None or g is None) else bool(a and g)
    verdict = ("НЕ СУДИТСЯ: судимых ячеек %d из %d" % (len(cs), WORKS_WINS)) if not full else (
        "РАБОТАЕТ (все 4 ячейки выиграны)" if wins == WORKS_WINS else ("НАБЛЮДЕНИЕ, не разрешение (3 из 4)" if wins == 3 else "НИЧЕГО НЕ ДОБАВЛЯЕТ К УСРЕДНЕНИЮ"))
    p_null = J.pb_tail([c["p_win"] for c in cs], wins) if cs else None
    return {"items": items, "killed": killed, "wins": wins, "ties": ties, "losses": losses, "n_cells": len(cs), "p_null": p_null, "verdict": verdict, "expected_wins": sum(c["p_win"] for c in cs)}


def render(tabs: dict, cells: list, sc: dict, probs: list) -> str:
    import provenance
    L = ["T-574 СУД: ВЫБОР ПО НАИМЕНЬШЕМУ ПОЛУ НА ЯЧЕЙКАХ T-573 (чистый старт %s..%s и наша лента F4 2022-06-01..2026-07-15)" % C.WINDOW,
         provenance.stamp(profile="кэши scripts/t573_judge.py (документы W через logs/t573_clean, метрики этапа 1 для F4), счёт движка не запускался; 100 свежих настроек пары (сид 1004); деньги - копилка, годовое ликвидационное отношение дохода к полу",
                          units={"пар": len(tabs), "судимых ячеек": len(judged(cells))}, window="W %s..%s; F4 2022-06-01..2026-07-15" % C.WINDOW, source="scripts/t574_floor_pick.py --run"), ""]
    if probs:
        L.append("СЧЁТ T-573 НЕПОЛНЫЙ ИЛИ НЕ ТОТ (%s): чтения ниже предварительные, вердикт не даётся, файл отчёта не пишется." % ", ".join(probs))
        L.append("")
    L.append("ПРАВИЛА записаны в docs/tasks.yaml T-574 (accept и predict_1007b) до прибора и до счёта: ворота T-573, предпроверка ранга по полу на прошедших ворота, выбор = наименьший пол на периоде выбора, суд против R1 с порогом ничьей %.2f, "
             "решающее правило: все 4 ячейки выиграны." % TIE)
    L.append("")
    L.append("1. ЯЧЕЙКИ (пара, период выбора -> судящий; прошло ворота; rho порядка по полу на прошедших; выбор: пол на выборе, годовое отношение на судящем против R1, разность и исход)")
    for c in cells:
        if "pick" not in c:
            L.append("   %-7s %s -> %s  НЕ СУДИТСЯ: %s" % (c["leg"], c["sel"], c["held"], c["skip"]))
            continue
        L.append("   %-7s %s -> %s  ворота %3d из %3d  rho пола %+.2f  | выбор %s: пол на выборе %.0f, годовое отношение на судящем %+.4f против R1 %+.4f, разность %+.4f: %s" % (
            c["leg"], c["sel"], c["held"], c["n_gate"], c["n"], c["floor_rho"], c["pick"], c["pick_floor_sel"], c["judge"]["yearly"], c["r1"], c["diff"], OUTCOME_WORD[c["outcome"]]))
    L.append("")
    L.append("2. ЧТО ДВИГАЛОСЬ (доход и пол выбора против средних по прошедшим ворота на судящем периоде; сделки выбора к медиане набора; вероятность, что СЛУЧАЙНЫЙ выбор выиграет эту ячейку)")
    for c in judged(cells):
        j = c["judge"]
        L.append("   %-7s %s -> %s  доход %.0f против %.0f, пол %.0f против %.0f, сделок %s (%sx); случайный выбор выигрывает с вероятностью %.2f" % (
            c["leg"], c["sel"], c["held"], j["income"], c["income_mean"], j["floor"], c["floor_mean"], j.get("trades"),
            ("%.2f" % j["trades_ratio"]) if j.get("trades_ratio") is not None else "-", c["p_win"]))
    L.append("")
    L.append("3. ПРЕДСКАЗАНИЕ predict_1007b (записано 07.10 21:13 до любого счёта) ПРОТИВ ЧИСЕЛ")
    for what, ok, num in sc["items"]:
        L.append("   %s - %s (%s)" % (what, VERDICT[ok], num))
    if sc["n_cells"]:
        L.append("   выигрышей %d из %d судимых ячеек; случайный выбор выигрывает в среднем %.2f ячейки; точный нуль: вероятность не менее %d выигрышей у случайного выбора p = %.3f" % (
            sc["wins"], sc["n_cells"], sc["expected_wins"], sc["wins"], sc["p_null"]))
    k = sc["killed"]
    L.append("   УБИЙЦА ((а) и (г) оба): %s" % ("СРАБОТАЛ по правилу, записанному до счёта: выбор по полу ничего не добавляет к усреднению, результат публикуется как отрицательный" if k
                                              else ("НЕ СУДИТСЯ" if k is None else "не сработал")))
    L.append("")
    L.append("4. ВЕРДИКТ ПО РЕШАЮЩЕМУ ПРАВИЛУ (все 4 ячейки выиграны): %s" % ("НЕ ДАЁТСЯ (счёт неполный)" if probs else sc["verdict"]))
    L.append("")
    L.append("ГРАНИЦА КОРПУСА: две пары и четыре зависимые ячейки (одна лента на период); 100 настроек - один случайный набор одного пространства; порядок по полу измерен на тех же ячейках, на которых теперь судится выбор; "
             "W посчитан на тиках Dukascopy без надбавки книги, F4 - карточки Робо с надбавкой: провайдер и мир издержек смешаны с периодом (как в T-573.1). Замена чемпиона без слова оператора не делается.")
    return "\n".join(L) + "\n"


def build(pairs=TJ.PAIRS, log=print) -> tuple:
    """(tabs, expected): the cells of T-573 read from their caches, and the number of candidates each pair should have."""
    C.register()
    tabs = TJ.collect(pairs, log)
    return tabs, {sym: len(C.S.candidate_names(sym)) for sym in pairs}


def run(pairs=TJ.PAIRS, write: bool = True, log=print) -> tuple:
    """(report text, written, why): the file is written only for a COMPLETE count of BOTH pairs; otherwise the report is printed and never kept. `why` is None, 'partial', 'window' or 'pairs'."""
    tabs, expected = build(pairs, log)
    probs = TJ.problems(tabs, expected, None)
    cs = cells_of(tabs)
    sc = score(cs)
    text = render(tabs, cs, sc, probs)
    why = probs[0] if probs else ("pairs" if tuple(pairs) != tuple(TJ.PAIRS) else None)
    written = bool(write) and why is None
    if written:
        os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
        with open(OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, written, why


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# self-test
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _tab(held_pick, n=10, others=0.3, floors=None, income=10.0, w_pick=None):
    """A pair of n candidates c1..cn: c1 has the lowest floor; on the judging period its yearly ratio is `held_pick`, the others' `others`; the floors are the same on both periods (the order carries over)."""
    fl = floors or [100.0 + 10.0 * i for i in range(n)]
    held = [held_pick] + [others] * (n - 1)
    sel = [w_pick if w_pick is not None else others] * n
    return TJ._hand(sel, held, floor=fl, income=income)


def _d_to_y(d, n=10, others=0.3):
    """The yearly ratio the pick needs for its difference from R1 to be d (R1 is the mean of the survivors, the pick among them): y = others + d * n / (n - 1)."""
    return others + d * n / float(n - 1)


def _row(outcome="win", leg="USDCAD", p_win=0.5, yearly=0.2, trades_ratio=0.5):
    return {"leg": leg, "sel": "W", "held": "F4", "pick": "c1", "outcome": outcome, "p_win": p_win, "judge": {"yearly": yearly, "trades_ratio": trades_ratio}}


def self_test() -> int:
    import contextlib
    import io
    import tempfile
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    names10 = ["c%d" % (i + 1) for i in range(10)]
    # the tie margin: a difference from R1 of 0.0099 is a TIE, 0.0101 a WIN, -0.0101 a LOSS, 0.02 a WIN, 0.005 (T-573.1's 0.0015 case) a TIE
    for d, want in ((0.0099, "tie"), (0.0101, "win"), (-0.0101, "loss"), (0.02, "win"), (0.005, "tie"), (-0.005, "tie"), (-0.02, "loss")):
        c = floor_cell(_tab(_d_to_y(d)), names10, "W", "F4")
        check("pick" in c and c["outcome"] == want and abs(c["diff"] - d) < 1e-9, "the tie margin: a difference of %+.4f from R1 is a %s (got %s, diff %s)" % (d, want, c.get("outcome"), c.get("diff")))
    c = floor_cell(_tab(_d_to_y(0.02)), names10, "W", "F4")
    check(c["pick"] == "c1" and c["pick_floor_sel"] == 100.0, "the pick is the LOWEST floor on the selection period (c1, 100)")
    check(abs(c["r1"] - (0.3 + (_d_to_y(0.02) - 0.3) / 10.0)) < 1e-9, "R1 is the mean yearly ratio of the survivors on the judging period (the pick included)")
    check(abs(c["p_win"] - 0.1) < 1e-9, "a random pick wins with the share of survivors above R1 + TIE: only the pick is above it, 1 of 10")
    c = floor_cell(_tab(0.3 - 0.5), names10, "W", "F4")
    check(c["outcome"] == "loss" and abs(c["p_win"] - 0.9) < 1e-9, "a pick far below R1: a loss, and 9 of 10 survivors are above R1 + TIE (a random pick would win with 0.9)")
    # ties among floors: the smallest name; no spread at all: no ranking to permit
    two_low = _tab(0.5, floors=[100.0, 100.0] + [110.0 + 10.0 * i for i in range(8)])
    check(floor_cell(two_low, names10, "W", "F4").get("pick") == "c1", "two candidates share the lowest floor: the pick is the smallest name (c1)")
    tie_tab = _tab(0.5, floors=[100.0] * 10)
    check(floor_cell(tie_tab, names10, "W", "F4").get("skip", "").startswith("ранг по полу не разрешён"), "equal floors everywhere: no spread, the floor ranking is NOT permitted (a cell is not judged on a ranking that does not exist)")
    # decomposition and trades
    three = _tab(0.5, floors=[130.0, 120.0, 100.0, 110.0, 140.0, 150.0, 160.0, 170.0, 180.0, 190.0])
    check(floor_cell(three, names10, "W", "F4").get("pick") == "c3", "the pick is the LOWEST floor, not the first name (c3 has 100)")
    tab = TJ._hand([0.3] * 10, [0.5] + [0.3] * 9, floor=[100.0 + 10 * i for i in range(10)], income=[10.0 + i for i in range(10)], f4_floor=[200.0 + 20 * i for i in range(10)])
    tab["c1"]["F4"]["trades"] = 5
    c = floor_cell(tab, names10, "W", "F4")
    check(c["judge"]["income"] == 10.0 and c["judge"]["floor"] == 200.0 and abs(c["income_mean"] - 14.5) < 1e-9 and abs(c["floor_mean"] - 290.0) < 1e-9,
          "income and floor of the pick are put apart against the survivors' means ON THE JUDGING PERIOD (floor 200 against 290; the selection-period floor is 100)")
    check(abs(c["judge"]["trades_ratio"] - 0.5) < 1e-9, "trades of the pick against the median of the survivors (5 against 10)")
    tab = TJ._hand([0.3] * 10, [0.3] + [0.305] * 4 + [0.295] * 5, floor=[100.0 + 10 * i for i in range(10)])
    c = floor_cell(tab, names10, "W", "F4")
    check(c["outcome"] == "tie" and c["p_win"] == 0.0, "survivors between R1 and R1 + TIE do not count as winners for a random pick (a win needs MORE than the margin): p_win 0.0")
    fl_w = [100.0 + 10 * i for i in range(9)] + [5000.0] * 7
    fl_4 = [100.0 + 10 * (8 - i) for i in range(9)] + [5000.0] * 7
    tab = TJ._hand([0.3] * 16, [0.5] + [0.3] * 15, floor=fl_w, f4_floor=fl_4)
    c = floor_cell(tab, ["c%d" % (i + 1) for i in range(16)], "W", "F4")
    check(c["n_gate"] == 9 and "pick" not in c and c.get("skip", "").startswith("ранг по полу не разрешён"),
          "the pre-check is measured over the SURVIVORS, the set the pick is made from: seven extreme candidates that the gate removes would make the whole pool look permitted")
    # the gate and the minimum set
    seven = ["c%d" % (i + 1) for i in range(7)]
    check(floor_cell(_tab(0.5, n=7), seven, "W", "F4").get("skip", "").startswith("после ворот 7"), "exactly 7 survivors: NOT JUDGED (the minimum is 8)")
    eight = ["c%d" % (i + 1) for i in range(8)]
    check("pick" in floor_cell(_tab(0.5, n=8), eight, "W", "F4"), "exactly 8 survivors: judged")
    tab = _tab(0.5, n=12)
    for nm in ("c8", "c9", "c10", "c11", "c12"):
        tab[nm]["W"]["income"] = -1.0                      # five losers on the selection period: 7 survivors
    check(floor_cell(tab, ["c%d" % (i + 1) for i in range(12)], "W", "F4").get("skip", "").startswith("после ворот 7"), "the gate removes the unprofitable candidates of the SELECTION period (income above zero)")
    tab = _tab(0.5, n=12, floors=[100.0] * 11 + [5000.0])
    check(floor_cell(tab, ["c%d" % (i + 1) for i in range(12)], "W", "F4").get("n_gate") == 11, "the gate removes a floor above 3 x the median of ALL candidates on the selection period")
    # the pre-check: a reversed order of the floors on the other period is refused
    tab = TJ._hand([0.3] * 12, [0.5] + [0.3] * 11, floor=[100.0 + 10 * i for i in range(12)], f4_floor=[100.0 + 10 * (11 - i) for i in range(12)])
    c = floor_cell(tab, ["c%d" % (i + 1) for i in range(12)], "W", "F4")
    check("pick" not in c and c.get("skip", "").startswith("ранг по полу не разрешён") and c["floor_rho"] < 0, "the floor order reversed on the other period: the ranking is NOT permitted, the cell is not judged")
    # the cells of a pair: two directions; a small pair: one skip row
    cs = cells_of({"A": _tab(0.5, n=12), "B": _tab(0.5, n=5)})
    check([(c["leg"], c["sel"], c["held"]) for c in cs] == [("A", "W", "F4"), ("A", "F4", "W"), ("B", "-", "-")] and "pick" not in cs[2] and cs[2]["skip"].startswith("полных кандидатов 5"),
          "cells_of: two directions for a pair, one NOT JUDGED row for a pair with fewer than 8 complete candidates")
    # the score: items, the killer, the verdict word, the exact null
    four_wins = [_row("win", "USDCAD", 0.5), _row("win", "USDCAD", 0.5), _row("win", "GBPCHF", 0.5, yearly=0.2), _row("win", "GBPCHF", 0.5, yearly=0.3)]
    s = score(four_wins)
    check(s["verdict"].startswith("РАБОТАЕТ") and s["wins"] == 4 and s["killed"] is False and s["items"][0][1] is False and s["items"][3][1] is False, "four wins: the pick WORKS, items (а) and (г) missed, the killer does not fire")
    check(abs(s["p_null"] - 0.0625) < 1e-9 and abs(s["expected_wins"] - 2.0) < 1e-9, "the exact null of 4 wins at p 0.5 per cell is 0.0625, the expected wins 2.0")
    check(score([_row("loss"), _row("loss"), _row("tie", "GBPCHF", yearly=0.0), _row("loss", "GBPCHF", yearly=0.1)])["items"][2][1] is True, "(в) a GBPCHF pick at exactly 0.0 is 'not above zero': hit")
    s = score([_row("loss"), _row("loss"), _row("tie", "GBPCHF", yearly=-0.1), _row("loss", "GBPCHF", yearly=0.1)])
    check(s["verdict"].startswith("НИЧЕГО НЕ ДОБАВЛЯЕТ") and s["killed"] is True and s["items"][0][1] is True and s["items"][3][1] is True and s["items"][2][1] is True, "no wins: adds nothing, (а) and (г) hit, the killer fires, (в) hit (a GBPCHF pick at -0.1)")
    s = score([_row("win"), _row("win"), _row("win", "GBPCHF"), _row("tie", "GBPCHF")])
    check(s["verdict"].startswith("НАБЛЮДЕНИЕ") and s["killed"] is False and s["items"][0][1] is False and s["items"][3][1] is True, "three wins of four: an observation, not a permission; (а) missed, (г) hit, the killer does not fire (it needs both)")
    s = score([_row("win"), _row("loss"), _row("loss", "GBPCHF"), _row("tie", "GBPCHF")])
    check(s["items"][0][1] is True and s["items"][3][1] is True and s["killed"] is True and s["verdict"].startswith("НИЧЕГО НЕ ДОБАВЛЯЕТ"), "one win of four: (а) and (г) hit, the killer fires")
    s = score([_row("win", trades_ratio=0.5), _row("win", trades_ratio=0.6), _row("win", "GBPCHF", trades_ratio=0.8), _row("win", "GBPCHF", trades_ratio=0.4)])
    check(s["items"][1][1] is True, "(б) three cells of four below 0.7 of the median trades: hit")
    s = score([_row("win", trades_ratio=0.5), _row("win", trades_ratio=0.8), _row("win", "GBPCHF", trades_ratio=0.9), _row("win", "GBPCHF", trades_ratio=0.4)])
    check(s["items"][1][1] is False, "(б) two cells of four below 0.7: missed")
    s = score([_row("win", "USDCAD"), _row("win", "USDCAD")])
    check(all(it[1] is None for it in s["items"][:2]) and s["items"][3][1] is None and s["killed"] is None and s["verdict"].startswith("НЕ СУДИТСЯ") and s["items"][2][1] is None,
          "two judged cells only: every item that needs four cells is NOT JUDGED, the killer too, and the verdict says so (a missing cell is not a miss)")
    s = score([])
    check(s["n_cells"] == 0 and s["p_null"] is None and s["killed"] is None, "no judged cell: no exact null, no killer")
    # the report: the words, the ASCII rule, the table
    tabs = {"USDCAD": _tab(_d_to_y(0.02), n=12), "GBPCHF": _tab(_d_to_y(0.02), n=12)}
    cs = cells_of(tabs)
    sc = score(cs)
    text = render(tabs, cs, sc, [])
    check("ВЫИГРЫШ" in text and "ГРАНИЦА КОРПУСА" in text and "T-574" in text and "точный нуль" in text, "the report names the outcome, the limit of the corpus, the task and the exact null")
    check(re.search("[−×≈≤≥±]", text) is None and "доход/пол" not in text, "the report carries no non-ASCII math glyph and not the string the table lint looks for")
    check("НЕ ДАЁТСЯ" in render(tabs, cs, sc, ["partial"]) and "вердикт не даётся" in render(tabs, cs, sc, ["partial"]), "a partial count: the verdict is NOT given and the report says why")
    text_tie = render({"A": _tab(_d_to_y(0.005), n=12)}, cells_of({"A": _tab(_d_to_y(0.005), n=12)}), score(cells_of({"A": _tab(_d_to_y(0.005), n=12)})), [])
    check("НИЧЬЯ" in text_tie and "ВЫИГРЫШ" not in text_tie.split("2. ЧТО ДВИГАЛОСЬ")[0], "a difference of 0.005 is printed as НИЧЬЯ, not as a win")
    # run(): complete -> written; partial -> not written; a subset of pairs -> printed, never kept
    real_build, real_out = globals()["build"], globals()["OUT_TXT"]
    with tempfile.TemporaryDirectory() as td:
        try:
            globals()["OUT_TXT"] = os.path.join(td, "T574.txt")
            full_tabs = {sym: _tab(_d_to_y(0.02), n=12) for sym in TJ.PAIRS}
            globals()["build"] = lambda pairs=TJ.PAIRS, log=print: ({s: full_tabs[s] for s in pairs}, {s: 12 + 2 for s in pairs})
            text_p, written_p, why_p = run(write=True, log=lambda *a: None)
            check(why_p == "partial" and written_p is False and not os.path.exists(globals()["OUT_TXT"]) and "ЧАСТИЧНЫЙ" not in text_p and "НЕПОЛНЫЙ" in text_p, "a count with fewer cells than candidates: PARTIAL, nothing is written")
            globals()["build"] = lambda pairs=TJ.PAIRS, log=print: ({s: full_tabs[s] for s in pairs}, {s: 12 for s in pairs})
            text_f, written_f, why_f = run(write=True, log=lambda *a: None)
            check(why_f is None and written_f is True and os.path.exists(globals()["OUT_TXT"]) and open(globals()["OUT_TXT"], encoding="utf-8").read() == text_f, "a complete count of both pairs: the file is written and equals the printed report")
            os.remove(globals()["OUT_TXT"])
            text_n, written_n, why_n = run(write=False, log=lambda *a: None)
            check(why_n is None and written_n is False and not os.path.exists(globals()["OUT_TXT"]), "--no-write: nothing is written even for a complete count")
            text_s, written_s, why_s = run(pairs=(TJ.PAIRS[0],), write=True, log=lambda *a: None)
            check(why_s == "pairs" and written_s is False and not os.path.exists(globals()["OUT_TXT"]), "a subset of the pairs is printed and never kept")
        finally:
            globals()["build"], globals()["OUT_TXT"] = real_build, real_out
    # main(): the exit code and the arguments
    saved = globals()["run"]
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            globals()["run"] = lambda pairs=TJ.PAIRS, write=True, log=print: ("REPORT\n", False, "partial")
            rc_partial = main(["--run", "--no-write"])
            globals()["run"] = lambda pairs=TJ.PAIRS, write=True, log=print: ("REPORT\n", True, None)
            rc_ok = main(["--run"])
        check(rc_partial == 3 and rc_ok == 0 and "REPORT" in buf.getvalue(), "main(): exit 3 for an incomplete count, 0 for a complete one, the report is printed")
    finally:
        globals()["run"] = saved
    print("t574_floor_pick self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.run:
        text, written, why = run(write=not a.no_write)
        print(text)
        if written:
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 3 if why in ("partial", "window") else 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
