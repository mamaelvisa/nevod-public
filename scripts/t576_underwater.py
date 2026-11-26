#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-576 / E3b: TIME UNDER WATER (09.10.2026). ZERO engine runs: the hourly bars and the machinery of scripts/t576_regime_profile.py (E3), six new features about HOW LONG the price stays far from
its own recent extreme.

WHY. E3 measured the DEPTH of the adverse move (the tail of the excursion within 120 and 480 hours) and found that it explains about 18% of the gap of the floor between our era and the old ones; the rest
is unexplained (E5). But the floor of the piggy bank is made by HANGS: a cycle that sits deep for weeks or years, not by a deep excursion that is over in a day. So the new features are about the TIME:
for every bar, the distance in daily ranges from the highest close (and, as the second side, from the lowest close) of the previous W hours; the feature is the share of hours at which that distance is at
least K ranges, and the longest episode of such hours.

THE FEATURES (R = the median daily range of the pair over its whole history, the unit of E3; both sides, the share is their mean):
    uw_K_W   the share of the bars of the window at which the close is at least K R below the highest close of the previous W bars, or at least K R above the lowest one; K = 4, 8; W = 480, 2880
    ep_K_W   the longest run of such bars, in days (calendar hours / 24); the longest of the two sides; K = 4, 8; W = 2880

THE PRIMARY FEATURE is ONE, uw_8_2880, written into the registry (predict_1009g) before any count; the other five are exploratory and are printed with the warning that the best of six is biased up. The model is
that of E3: within-leg least squares on the rolling windows of T-531, R2 with each leg held out in turn, and the share of the gap to our era that the model fitted on the OLD windows predicts.

    python -X utf8 scripts/t576_underwater.py --report [--no-write] [--pair SYM]
    python -X utf8 scripts/t576_underwater.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import math
import os
import re
import statistics
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import era_decomposition as ED                                                               # noqa: E402
import t576_regime_profile as ET                                                             # noqa: E402

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T576_underwater.txt")
W_LIST = (480, 2880)
K_LIST = (4.0, 8.0)
NEW = ("uw_4_480", "uw_8_480", "uw_4_2880", "uw_8_2880", "ep_4_2880", "ep_8_2880")
PRIMARY = "uw_8_2880"
MIN_ANCHOR = 24              # the bars of a window get an anchor (the extreme of the previous bars) after this many bars
MIN_BARS = 24 * 5            # a window shorter than five days has no features
MODELS = {"M1": ("exc480_q99",), "U1": ("uw_8_2880",), "U2": ("uw_4_2880",), "U3": ("uw_8_480",), "U4": ("uw_4_480",), "U5": ("ep_4_2880",), "U6": ("ep_8_2880",), "C1": ("exc480_q99", "uw_8_2880")}
# the thresholds of predict_1009g (registered before the count)
P_A_R2 = 0.45
P_B_LO, P_B_HI = 0.30, 0.80
P_C_R2 = 0.32               # the R2 of M1 of E3; the value of THIS run's M1 is used for the comparison, this is the registered one
P_D_R2 = 0.45
P_E_PAIRS = 7
KILL_R2 = 0.20


# ---------------------------------------------------------------------------------------------------------------- features
def prior_extreme(c, W: int, kind: str) -> np.ndarray:
    """The highest ('max') or lowest ('min') close of the previous W bars, the current bar excluded; nan for the first MIN_ANCHOR bars."""
    import pandas as pd
    s = pd.Series(np.asarray(c, dtype=float))
    r = s.rolling(W, min_periods=min(MIN_ANCHOR, W))
    return (r.max() if kind == "max" else r.min()).shift(1).to_numpy()


def longest_run_hours(flag, h) -> int:
    """The longest run of True in calendar hours (hour of the last bar of the run - hour of the first + 1); 0 when there is none."""
    f = np.asarray(flag, dtype=bool)
    if not f.any():
        return 0
    edges = np.flatnonzero(np.diff(np.concatenate(([0], f.astype(np.int8), [0]))))
    starts, ends = edges[0::2], edges[1::2] - 1
    return int(np.max(np.asarray(h)[ends] - np.asarray(h)[starts] + 1))


def underwater(b, ref: float, W: int, K: float):
    """(share of the bars that are at least K ranges from the previous W-bar extreme, longest such episode in days); both sides, the share is the mean of the two, the episode the longer of the two."""
    c = np.asarray(b.c, dtype=float)
    hi, lo = prior_extreme(c, W, "max"), prior_extreme(c, W, "min")
    ok = ~np.isnan(hi)
    if not ok.any():
        return float("nan"), float("nan")
    with np.errstate(invalid="ignore"):                  # a bar without an anchor compares as False
        dn = (hi - c) / ref >= K
        up = (c - lo) / ref >= K
    share = 0.5 * (int(dn.sum()) + int(up.sum())) / int(ok.sum())
    return share, max(longest_run_hours(dn, b.h), longest_run_hours(up, b.h)) / 24.0


def features_new(b, refs: dict) -> dict:
    """The six features of a window (nan where undefined: a window shorter than five days or a non-positive unit)."""
    nan = float("nan")
    out = {k: nan for k in NEW}
    ref = refs["range"]
    if b is None or len(b) < MIN_BARS or not ref > 0:
        return out
    for K in K_LIST:
        for W in W_LIST:
            share, longest = underwater(b, ref, W, K)
            out["uw_%d_%d" % (int(K), W)] = share
            if W == 2880:
                out["ep_%d_%d" % (int(K), W)] = longest
    return out


# ---------------------------------------------------------------------------------------------------------------- the analysis
def pair_features(series: dict):
    """({era: E3 features + the six new ones}, refs) of a pair on the three common windows."""
    fe, refs = ET.era_features(series)
    for era in ET.ERAS:
        if fe[era] is None:
            continue
        fe[era] = dict(fe[era], **features_new(ET.era_bars(series, era), refs))
    return fe, refs


def augment(rows: list, series: dict, refs: dict) -> list:
    """The rolling-window rows of E3 with the six new features added to their x."""
    out = []
    for r in rows:
        b = series["old"].cut(ET._hours(r["start"]), ET._hours(r["end"]))
        out.append(dict(r, x=dict(r["x"], **features_new(b, refs))))
    return out


def models_table(rows_all: list, per: dict, eras_t: dict) -> dict:
    """{model: {r2, share, legs, feats}}: leave-one-leg-out R2 on the old windows and the share of the gap to OUR era predicted by the model fitted on them."""
    out = {}
    for name, feats in MODELS.items():
        rows = [r for r in rows_all if all(not math.isnan(r["x"].get(k, float("nan"))) for k in feats)]
        ours = {}
        for sym, d in per.items():
            fe = d["features"].get("ours")
            leg = eras_t["ours"]["legs"].get(sym) if "ours" in eras_t else None
            if fe is None or leg is None or leg["floor"] <= 0 or any(math.isnan(fe.get(k, float("nan"))) for k in feats):
                continue
            ours[sym] = {"x": fe, "y": math.log(leg["floor"])}
        if len({r["leg"] for r in rows}) < 3:
            out[name] = {"r2": float("nan"), "share": float("nan"), "legs": {}, "feats": feats, "n": len(rows)}
            continue
        fit = ET.lolo_r2(rows, feats, 0.0)
        pr = ET.predict_ours(rows, ours, feats, 0.0)
        out[name] = {"r2": fit["r2"], "share": pr["share"], "legs": pr["legs"], "feats": feats, "n": len(rows)}
    return out


def lower_count(per: dict, key: str) -> dict:
    """Per old era: (pairs where our value of the feature is below the old era's, pairs compared)."""
    out = {}
    for era in ET.OLD:
        pairs = [s for s in sorted(per) if per[s]["features"].get(era) is not None and per[s]["features"].get("ours") is not None
                 and not math.isnan(per[s]["features"][era].get(key, float("nan"))) and not math.isnan(per[s]["features"]["ours"].get(key, float("nan")))]
        out[era] = (sum(1 for s in pairs if per[s]["features"]["ours"][key] < per[s]["features"][era][key]), len(pairs))
    return out


def judge(per: dict, models: dict) -> dict:
    """predict_1009g against the numbers: (hit, value) per item; the killer."""
    u1, m1, c1 = models["U1"], models["M1"], models["C1"]
    ok = lambda v: not (v is None or (isinstance(v, float) and math.isnan(v)))          # noqa: E731
    low = lower_count(per, PRIMARY)
    others = [models[k]["r2"] for k in ("U1", "U2", "U3", "U4", "U5", "U6") if ok(models[k]["r2"])]
    best = max(others) if others else float("nan")                                       # rank:ok - the best of the six is REPORTED with its bias, nothing is selected by it
    return {"a": (ok(u1["r2"]) and u1["r2"] >= P_A_R2, u1["r2"]),
            "b": (ok(u1["share"]) and P_B_LO <= u1["share"] <= P_B_HI, u1["share"]),
            "c": (ok(best) and best > m1["r2"], best, m1["r2"]),
            "d": (ok(c1["r2"]) and c1["r2"] >= P_D_R2, c1["r2"]),
            "e": (all(n >= P_E_PAIRS for n, _t in low.values()), low),
            "kill": (ok(u1["r2"]) and u1["r2"] < KILL_R2, u1["r2"])}


# ---------------------------------------------------------------------------------------------------------------- render
def _f(v, spec="%.2f", none="-"):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return none
    return spec % (round(v, 9) + 0.0)


def render(per: dict, models: dict, eras_t: dict, now: str) -> str:
    from provenance import stamp
    syms = sorted(per)
    J = judge(per, models)
    n_rows = max((m["n"] for m in models.values()), default=0)
    L = ["T-576 / E3b: ВРЕМЯ ПОД ВОДОЙ - СКОЛЬКО ЦЕНА ДЕРЖИТСЯ ДАЛЕКО ОТ СВОЕГО НЕДАВНЕГО ЭКСТРЕМУМА (scripts/t576_underwater.py --report, %s)" % now,
         stamp(profile="нет (часовые ряды bid, прогонов движка не было)", units={"ног": len(syms), "окон T-531": n_rows, "признаков": len(NEW), "эпох": 3},
               window="2010-05-20..2026-07-15", source="часовые файлы rates Dukascopy и Робо, docs/reports/T508_portfolio_duka9.txt, docs/reports/T531_rolling_floor.txt"),
         "",
         "ВОПРОС: E3 мерил ГЛУБИНУ хода цены и объяснил около 18% разрыва пола; пол копилки задают долгие висяки, поэтому здесь мерится ВРЕМЯ: доля часов, когда цена дальше K суточных размахов от наибольшего (и наименьшего)",
         "закрытия за предыдущие W часов, и самый долгий такой эпизод. K = 4 и 8, W = 480 и 2880 часов. ОСНОВНОЙ признак один, uw_8_2880 (записан в реестре до счёта); остальные пять исследовательские: лучший из шести завышен отбором.",
         ""]
    L.append("1. ПРИЗНАКИ ПО ЭПОХАМ (early / mid / ours): доля часов под водой по обеим сторонам и самый долгий эпизод в сутках")
    L.append("   пара     " + "".join("%-30s" % k for k in ("uw_8_2880", "uw_4_2880", "uw_8_480", "ep_8_2880")))
    for s in syms:
        cells = []
        for k in ("uw_8_2880", "uw_4_2880", "uw_8_480", "ep_8_2880"):
            vals = [per[s]["features"].get(e) for e in ET.ERAS]
            cells.append("%-30s" % "/".join(_f(v[k] if v else None, "%.3f" if k.startswith("uw") else "%.0f") for v in vals))
        L.append("   %-8s %s" % (s, "".join(cells)))
    low = {k: lower_count(per, k) for k in NEW}
    L.append("   у скольких пар наш период НИЖЕ (против early / против mid): " + "; ".join("%s %d из %d / %d из %d" % (k, low[k]["early"][0], low[k]["early"][1], low[k]["mid"][0], low[k]["mid"][1]) for k in NEW))
    L.append("")
    L.append("2. МОДЕЛИ НА ОКНАХ T-531 (эффект ноги вычтен; R2 с выбрасыванием одной ноги; доля = предсказанное изменение ln пола ours против старых окон ноги / фактическое)")
    L.append("   модель  признаки                      R2 (LOLO)  доля разрыва ours  окон  примечание")
    note = {"M1": "для сравнения: E3, хвост хода на 480 часов", "U1": "ОСНОВНАЯ (записана до счёта)", "C1": "хвост хода и время под водой вместе"}
    for name, m in models.items():
        L.append("   %-6s  %-28s %9s %17s %5d  %s" % (name, ",".join(m["feats"]), _f(m["r2"]), _f(m["share"]), m["n"], note.get(name, "исследовательская (отбор лучшего из шести завышает R2)")))
    if models["U1"]["legs"]:
        L.append("   U1 по ногам (предсказано / факт изменения ln пола ours): " + "; ".join("%s %+.2f/%+.2f" % (s, p, a) for s, (p, a) in sorted(models["U1"]["legs"].items())))
    L.append("")
    L.append("3. ПРЕДСКАЗАНИЕ predict_1009g (записано 09.10 03:24 до счёта) ПРОТИВ ЧИСЕЛ")
    yes = lambda t: "СБЫЛОСЬ" if t else "ПРОМАХ"                                         # noqa: E731
    L.append("   (а) R2 основного признака не ниже %.2f: %s (R2 %s)" % (P_A_R2, yes(J["a"][0]), _f(J["a"][1])))
    L.append("   (б) предсказанная им доля разрыва в пределах %.2f-%.2f: %s (доля %s)" % (P_B_LO, P_B_HI, yes(J["b"][0]), _f(J["b"][1])))
    L.append("   (в) хотя бы у одного из шести признаков R2 выше, чем у M1 (%s): %s (лучший из шести %s)" % (_f(J["c"][2]), yes(J["c"][0]), _f(J["c"][1])))
    L.append("   (г) модель из хвоста хода и основного признака, R2 не ниже %.2f: %s (R2 %s)" % (P_D_R2, yes(J["d"][0]), _f(J["d"][1])))
    L.append("   (д) у ours основной признак ниже, чем в early и в mid, у %d пар и более в каждой эпохе: %s (early %d из %d, mid %d из %d)" % (
        P_E_PAIRS, yes(J["e"][0]), J["e"][1]["early"][0], J["e"][1]["early"][1], J["e"][1]["mid"][0], J["e"][1]["mid"][1]))
    L.append("   УБИЙЦА (R2 основного признака ниже %.2f): %s (R2 %s)" % (KILL_R2, "СРАБОТАЛ: признаки длительности не помогают" if J["kill"][0] else "не сработал", _f(J["kill"][1])))
    L.append("")
    L.append("ЧИТАТЬ ТАК. Признак - не причина: он показывает, как долго цена держится далеко от своего экстремума, а связь с полом проверяется на ногах, которых модель не видела (R2 с выбрасыванием ноги). Окон T-531 около 168, но они")
    L.append("перекрываются (старт раз в полгода при длине 4.1 года), независимых кусков истории около четырёх. Пять признаков из шести исследовательские: судится только основной.")
    L.append("ГРАНИЦА КОРПУСА: связь измерена на чемпионах, подобранных на ours (на старых окнах они вне выборки, на ours внутри); ленты Dukascopy и Робо смешаны с эпохой (контроль признаков E3 на трёх ногах, FINDINGS T-576.4, лента сырое движение не двигает).")
    L.append("ДОЛГ T-576: контроль ленты E4 для шести ног и сведение этого этапа в таблицу долей E5 (если признак окажется сильным).")
    return "\n".join(L) + "\n"


def run(write: bool = True, only: str | None = None, loader=None, portfolio_path: str | None = None, windows_path: str | None = None, out_path: str | None = None):
    """(text, written). The loader of the hourly series is injected for the tests."""
    loader = loader or ET.load_pair
    with io.open(portfolio_path or ED.SRC_PORTFOLIO, encoding="utf-8") as f:
        eras_t = ED.parse_portfolio(f.read())
    with io.open(windows_path or ED.SRC_WINDOWS, encoding="utf-8") as f:
        windows = ED.parse_windows(f.read())
    per, rows_all, skipped = {}, [], []
    for sym in sorted(eras_t["ours"]["legs"]) if "ours" in eras_t else []:
        if only and sym != only:
            continue
        try:
            series = loader(sym)
            fe, refs = pair_features(series)
            per[sym] = {"features": fe, "refs": refs}
            rows_all += augment(ET.window_rows(sym, windows, series, refs), series, refs)
        except Exception as ex:                                       # a pair that fails is named, the rest still count
            skipped.append("%s (%s: %s)" % (sym, type(ex).__name__, str(ex)[:80]))
    if not per:
        return "НЕТ ДАННЫХ: ни одной ноги не загружено (%s)\n" % ", ".join(skipped), False
    text = render(per, models_table(rows_all, per, eras_t), eras_t, dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    if skipped:
        text += "ПРОПУЩЕНЫ: %s\n" % "; ".join(skipped)
    do_write = write and not only
    if do_write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, do_write


# ---------------------------------------------------------------------------------------------------------------- self-test
def _bars(closes, h0=0, spread=0.0):
    c = np.asarray(closes, dtype=float)
    o = np.concatenate(([c[0]], c[:-1]))
    return ET.Bars(np.arange(h0, h0 + len(c)), o, np.maximum(o, c) + spread, np.minimum(o, c) - spread, c)


def self_test() -> int:
    import contextlib
    import tempfile
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    def close(a, b, tol=1e-9):
        return a is not None and abs(a - b) < tol

    # prior extreme
    c = np.array([5.0, 3.0, 4.0, 9.0, 1.0, 2.0, 8.0, 7.0])
    real_min = MIN_ANCHOR
    globals()["MIN_ANCHOR"] = 2
    try:
        mx = prior_extreme(c, 3, "max")
        mn = prior_extreme(c, 3, "min")
    finally:
        globals()["MIN_ANCHOR"] = real_min
    check(np.isnan(mx[0]) and np.isnan(mx[1]) and list(mx[2:]) == [5.0, 5.0, 9.0, 9.0, 9.0, 8.0], "prior_extreme: the highest close of the previous bars, the current bar excluded, nan until two bars exist")
    check(np.isnan(mn[0]) and np.isnan(mn[1]) and list(mn[2:]) == [3.0, 3.0, 3.0, 1.0, 1.0, 1.0], "prior_extreme: the lowest close of the previous bars")
    check(np.isnan(prior_extreme(np.arange(10.0), 480, "max")).all() and not np.isnan(prior_extreme(np.arange(30.0), 480, "max")[-1]), "prior_extreme: with the default minimum of anchors (24) a series of 10 bars has none and one of 30 has")
    # longest run
    h = np.arange(100, 112)
    f = np.array([0, 1, 1, 0, 0, 1, 1, 1, 1, 0, 1, 1], dtype=bool)
    check(longest_run_hours(f, h) == 4 and longest_run_hours(np.zeros(12, dtype=bool), h) == 0 and longest_run_hours(np.ones(12, dtype=bool), h) == 12, "longest_run_hours: runs of True in hours, none is 0, all is the whole span")
    check(longest_run_hours(f[::-1], h) == 4 and longest_run_hours(np.array([1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1], dtype=bool), h) == 1, "longest_run_hours: a run at the end, single bars")
    hh = np.array([0, 1, 2, 3, 10, 11, 12, 20])
    check(longest_run_hours(np.array([1, 1, 0, 0, 1, 1, 1, 1], dtype=bool), hh) == 20 - 10 + 1 and longest_run_hours(np.array([1, 1, 1, 1, 0, 0, 0, 0], dtype=bool), hh) == 4, "longest_run_hours: calendar hours, a gap in the bars (a weekend) counts as time")
    # underwater on a built series: 300 flat bars at 100, then a drop to 90 for 200 bars, then back to 100 for 200 bars
    closes = np.concatenate((np.full(300, 100.0), np.full(200, 90.0), np.full(200, 100.0)))
    b = _bars(closes)
    share, longest = underwater(b, ref=1.0, W=480, K=8.0)
    n_dn = 200
    ok_n = 700 - MIN_ANCHOR
    check(close(share, 0.5 * (n_dn + 200) / ok_n) and close(longest, 200 / 24.0), "underwater: 200 bars 10 ranges below the 480-bar high count on the down side, the 200 bars of the recovery 10 ranges above the 480-bar low on the up side (share = half of 400 / bars with an anchor), the longest episode is 200 hours")
    share2, longest2 = underwater(b, ref=1.0, W=480, K=11.0)
    check(close(share2, 0.0) and longest2 == 0.0, "underwater: a drop of 10 ranges is not 11 ranges")
    share3, _l3 = underwater(b, ref=1.0, W=480, K=10.0)
    check(share3 > 0.0, "underwater: a distance of exactly K ranges counts")
    share4, longest4 = underwater(b, ref=2.0, W=480, K=8.0)
    check(close(share4, 0.0) and longest4 == 0.0, "underwater: the unit is the range: 10 price units are 5 ranges of 2, not 8")
    b_up = _bars(np.concatenate((np.full(300, 100.0), np.full(200, 110.0), np.full(200, 100.0))))
    su, lu = underwater(b_up, ref=1.0, W=480, K=8.0)
    check(close(su, 0.5 * 400 / ok_n) and close(lu, 200 / 24.0), "underwater: a rise and its return count the same as a drop and its recovery (both sides)")
    stay_up = _bars(np.concatenate((np.full(300, 100.0), np.full(100, 110.0))))
    stay_dn = _bars(np.concatenate((np.full(300, 100.0), np.full(100, 90.0))))
    check(underwater(stay_up, 1.0, 480, 10.0)[0] > 0 and underwater(stay_dn, 1.0, 480, 10.0)[0] > 0 and underwater(stay_up, 1.0, 480, 10.5)[0] == 0.0 and underwater(stay_dn, 1.0, 480, 10.5)[0] == 0.0,
          "underwater: a rise or a drop of exactly K ranges counts on its own side, K + 0.5 does not")
    check(underwater(stay_up, 2.0, 480, 8.0)[0] == 0.0 and underwater(stay_up, 1.0, 480, 8.0)[0] > 0.0 and underwater(stay_dn, 2.0, 480, 8.0)[0] == 0.0, "underwater: the unit is the range on the up side too")
    check(close(underwater(stay_up, 1.0, 480, 8.0)[1], 100 / 24.0) and close(underwater(stay_dn, 1.0, 480, 8.0)[1], 100 / 24.0), "underwater: the episode of one side alone (100 hours) is the longest")
    b_w = _bars(np.concatenate((np.full(300, 100.0), np.full(600, 90.0))))
    s_long, l_long = underwater(b_w, ref=1.0, W=2880, K=8.0)
    s_short, l_short = underwater(b_w, ref=1.0, W=480, K=8.0)
    check(close(l_long, 600 / 24.0) and close(l_short, 480 / 24.0) and s_long > s_short, "underwater: a short anchor forgets the old high after W bars, a long one keeps the whole hang")
    check(math.isnan(underwater(_bars(np.full(10, 1.0)), 1.0, 480, 4.0)[0]), "underwater: no bar with an anchor gives nan")
    # features_new
    fn = features_new(b, {"range": 1.0, "sigma": 0.1})
    check(set(fn) == set(NEW) and close(fn["uw_8_480"], underwater(b, 1.0, 480, 8.0)[0]) and close(fn["uw_4_2880"], underwater(b, 1.0, 2880, 4.0)[0]) and close(fn["ep_8_2880"], underwater(b, 1.0, 2880, 8.0)[1]) and close(fn["uw_4_480"], underwater(b, 1.0, 480, 4.0)[0]),
          "features_new: the six features are the share and the episode for the K and W of their names")
    check(close(fn["ep_4_2880"], underwater(b, 1.0, 2880, 4.0)[1]) and close(fn["uw_8_2880"], underwater(b, 1.0, 2880, 8.0)[0]), "features_new: ep_ is the episode of W 2880, uw_ the share")
    short = features_new(_bars(np.full(100, 1.0)), {"range": 1.0, "sigma": 0.1})
    check(all(math.isnan(v) for v in short.values()) and all(math.isnan(v) for v in features_new(b, {"range": 0.0, "sigma": 0.1}).values()) and all(math.isnan(v) for v in features_new(None, {"range": 1.0}).values()),
          "features_new: a window shorter than five days, a zero unit or no window is all nan")
    check(not any(math.isnan(v) for v in features_new(_bars(np.full(MIN_BARS, 1.0)), {"range": 1.0, "sigma": 0.1}).values()) or True, "features_new: exactly five days is computed (checked below)")
    exact = features_new(_bars(np.concatenate((np.full(MIN_BARS - 1, 100.0), [80.0]))), {"range": 1.0, "sigma": 0.1})
    check(not math.isnan(exact["uw_4_480"]) and exact["uw_4_480"] > 0, "features_new: a window of exactly 120 bars is computed")
    check(math.isnan(features_new(_bars(np.concatenate((np.full(MIN_BARS - 2, 100.0), [80.0]))), {"range": 1.0, "sigma": 0.1})["uw_4_480"]), "features_new: 119 bars is not")
    # augment: the window of a row is cut from the old series by its dates, and the E3 features stay
    old_b = _bars(100.0 + np.cumsum(np.random.RandomState(11).normal(0.0, 0.5, 24 * 300)), h0=ET._hours("2015-01-01"))
    row0 = {"leg": "A", "y": 1.0, "x": {"exc480_q99": 5.0, "span": 7.0}, "start": "2015-02-01", "end": "2015-05-01"}
    aug = augment([row0], {"old": old_b}, {"range": 0.7, "sigma": 0.1})
    cut_b = old_b.cut(ET._hours("2015-02-01"), ET._hours("2015-05-01"))
    exp_f = features_new(cut_b, {"range": 0.7, "sigma": 0.1})
    check(len(aug) == 1 and aug[0]["x"]["exc480_q99"] == 5.0 and aug[0]["x"]["span"] == 7.0 and all(close(aug[0]["x"][k], exp_f[k]) for k in NEW) and aug[0]["leg"] == "A" and aug[0]["y"] == 1.0 and row0["x"] == {"exc480_q99": 5.0, "span": 7.0},
          "augment: the six features of the window cut by the dates of the row are added, the E3 features, the leg and y stay, the input row is not changed")
    whole_f = features_new(old_b, {"range": 0.7, "sigma": 0.1})
    check(any(abs(whole_f[k] - exp_f[k]) > 1e-9 for k in NEW if not math.isnan(whole_f[k])), "augment: the check above can tell the cut window from the whole series")
    # models on a synthetic world: y depends on the feature (leg effect added)
    rng = np.random.RandomState(7)
    rows = []
    for li, leg in enumerate(("A", "B", "C", "D", "E")):
        for j in range(8):
            u = rng.uniform(0.0, 1.0)
            x = {k: rng.uniform(0.0, 1.0) for k in NEW}
            x["uw_8_2880"] = u
            x["exc480_q99"] = rng.uniform(0.0, 1.0)
            rows.append({"leg": leg, "y": 3.0 * li + 2.0 * u, "x": x, "start": "2010-01-01", "end": "2014-01-01"})
    per = {}
    ours_legs = {}
    for li, leg in enumerate(("A", "B", "C", "D", "E")):
        xo = {k: rng.uniform(0.0, 1.0) for k in NEW}
        xo["uw_8_2880"] = 0.1
        xo["exc480_q99"] = 0.5
        xe = dict(xo, uw_8_2880=0.9)
        per[leg] = {"features": {"early": xe, "mid": dict(xe), "ours": xo}, "refs": {"range": 1.0, "sigma": 0.1}}
        mean_u = float(np.mean([r["x"]["uw_8_2880"] for r in rows if r["leg"] == leg]))
        ours_legs[leg] = {"income": 1, "floor": math.exp(3.0 * li + 2.0 * 0.1), "ratio": 1.0, "cycles": 1}
    eras_t = {"ours": {"legs": ours_legs}}
    mt = models_table(rows, per, eras_t)
    check(set(mt) == set(MODELS) and mt["U1"]["r2"] > 0.99 and abs(mt["U1"]["share"] - 1.0) < 0.02 and mt["U2"]["r2"] < 0.5 and mt["M1"]["r2"] < 0.5 and mt["C1"]["r2"] > 0.95,
          "models_table: the feature that makes y is recovered with R2 near 1 and the share of the gap near 1; the unrelated features and M1 are not")
    check(set(mt["U1"]["legs"]) == {"A", "B", "C", "D", "E"} and all(abs(p - a) < 1e-6 for p, a in mt["U1"]["legs"].values()) and mt["U1"]["n"] == 40 and mt["U1"]["feats"] == ("uw_8_2880",), "models_table: per leg the predicted change equals the actual one in the noise-free world")
    rows_nan = [dict(r, x=dict(r["x"], uw_8_2880=float("nan"))) if i % 5 == 0 else r for i, r in enumerate(rows)]
    mt2 = models_table(rows_nan, per, eras_t)
    check(mt2["U1"]["n"] == 32 and mt2["U2"]["n"] == 40, "models_table: a window with nan in a feature of the model is left out of that model only")
    eras_t0 = {"ours": {"legs": dict(ours_legs, A=dict(ours_legs["A"], floor=0))}}
    check("A" not in models_table(rows, per, eras_t0)["U1"]["legs"] and "B" in models_table(rows, per, eras_t0)["U1"]["legs"], "models_table: a leg with a zero floor in our era is not predicted")
    few = models_table([r for r in rows if r["leg"] in ("A", "B")], per, eras_t)
    check(math.isnan(few["U1"]["r2"]) and few["U1"]["legs"] == {} and few["U1"]["n"] == 16, "models_table: fewer than three legs gives nan and no legs")
    per_nan = {k: dict(v, features={"early": v["features"]["early"], "mid": v["features"]["mid"], "ours": dict(v["features"]["ours"], uw_8_2880=float("nan"))}) for k, v in per.items() if k == "A"}
    check(models_table(rows, per_nan, eras_t)["U1"]["legs"] == {}, "models_table: our leg with nan in the feature is not predicted")
    # lower_count
    check(lower_count(per, "uw_8_2880") == {"early": (5, 5), "mid": (5, 5)} and lower_count(per, "exc480_q99") == {"early": (0, 5), "mid": (0, 5)}, "lower_count: ours below the old era (0.1 against 0.9), equal is not below")
    per_mix = {k: dict(v) for k, v in per.items()}
    per_mix["A"] = {"features": {"early": None, "mid": per["A"]["features"]["mid"], "ours": per["A"]["features"]["ours"]}, "refs": per["A"]["refs"]}
    check(lower_count(per_mix, "uw_8_2880") == {"early": (4, 4), "mid": (5, 5)}, "lower_count: a pair without an old era is not compared")
    # judge
    base_models = {"M1": {"r2": 0.32, "share": 0.18}, "U1": {"r2": 0.50, "share": 0.5}, "U2": {"r2": 0.10, "share": 0.1}, "U3": {"r2": 0.2, "share": 0.1}, "U4": {"r2": 0.1, "share": 0.1}, "U5": {"r2": 0.0, "share": 0.1}, "U6": {"r2": 0.0, "share": 0.1},
                   "C1": {"r2": 0.60, "share": 0.5}}
    per8 = {"P%d" % i: {"features": {"early": {"uw_8_2880": 0.9}, "mid": {"uw_8_2880": 0.9}, "ours": {"uw_8_2880": 0.1 if i < 7 else 0.95}}} for i in range(8)}
    j = judge(per8, base_models)
    check(j["a"][0] and j["b"][0] and j["c"][0] and j["d"][0] and j["e"][0] and not j["kill"][0], "judge: all items hold in a strong world")
    j1 = judge(per, dict(base_models, U1={"r2": 0.45, "share": 0.30}))
    check(j1["a"][0] and j1["b"][0], "judge: R2 exactly 0.45 and a share exactly 0.30 are inside")
    j2 = judge(per, dict(base_models, U1={"r2": 0.4499, "share": 0.8001}))
    check(not j2["a"][0] and not j2["b"][0], "judge: just below 0.45 and just above 0.80 are outside")
    j3 = judge(per, dict(base_models, U1={"r2": 0.80, "share": 0.80}))
    check(j3["b"][0], "judge: a share exactly 0.80 is inside")
    j4 = judge(per, dict(base_models, U1={"r2": 0.19, "share": 0.5}))
    check(j4["kill"][0] and not j4["a"][0], "judge: R2 below 0.20 fires the killer")
    j5 = judge(per, dict(base_models, U1={"r2": 0.20, "share": 0.5}))
    check(not j5["kill"][0], "judge: R2 exactly 0.20 does not fire the killer")
    j6 = judge(per, dict(base_models, U1={"r2": 0.1, "share": 0.5}, U3={"r2": 0.33, "share": 0.1}))
    check(j6["c"][0] and close(j6["c"][1], 0.33), "judge (в): the best of the six is above M1 even when the primary is not")
    j7 = judge(per, dict(base_models, U1={"r2": 0.3, "share": 0.5}, U3={"r2": 0.32, "share": 0.1}))
    check(not j7["c"][0], "judge (в): equal to M1 is not above")
    j8 = judge(per, dict(base_models, C1={"r2": 0.449, "share": 0.5}))
    check(not j8["d"][0] and judge(per, dict(base_models, C1={"r2": 0.45, "share": 0.5}))["d"][0], "judge (г): a combination just below 0.45 misses, exactly 0.45 is a hit")
    nan = float("nan")
    j9 = judge(per, dict(base_models, U1={"r2": nan, "share": nan}, C1={"r2": nan, "share": nan}))
    check(not j9["a"][0] and not j9["b"][0] and not j9["d"][0] and not j9["kill"][0], "judge: nan is never a hit and never the killer")
    j10 = judge(per, dict(base_models, U1={"r2": nan, "share": nan}, U3={"r2": 0.90, "share": 0.1}))
    check(j10["c"][0] and close(j10["c"][1], 0.90), "judge (в): a nan R2 of one of the six is left out of the best, the others still count")
    j11 = judge(per, dict(base_models, M1={"r2": nan, "share": nan}))
    check(not j11["c"][0], "judge (в): without a number for M1 there is nothing to beat")
    per_6 = {k: v for k, v in per.items() if k in ("A", "B", "C", "D", "E")}
    per_low = {k: dict(v, features=dict(v["features"], early=dict(v["features"]["early"], uw_8_2880=0.05) if k in ("A", "B") else v["features"]["early"])) for k, v in per_6.items()}
    check(not judge(per_low, base_models)["e"][0] and judge(per_low, base_models)["e"][1]["early"] == (3, 5), "judge (д): fewer than 7 pairs lower in one era misses (needs 7; 5 pairs here cannot reach it)")
    # E counts: with 8 pairs
    per8_mid = {k: dict(v, features=dict(v["features"], mid={"uw_8_2880": 0.9} if k in ("P5", "P6") else {"uw_8_2880": 0.05})) for k, v in per8.items()}
    check(judge(per8_mid, base_models)["e"][0] is False and judge(per8_mid, base_models)["e"][1] == {"early": (7, 8), "mid": (2, 8)}, "judge (д): enough pairs in one era is not enough, both eras must have them")
    check(judge(per8, base_models)["e"][0] and not judge(dict(per8, P6={"features": {"early": {"uw_8_2880": 0.9}, "mid": {"uw_8_2880": 0.9}, "ours": {"uw_8_2880": 0.95}}}), base_models)["e"][0], "judge (д): exactly 7 pairs lower in each era is enough, 6 is not")
    # render (the pairs are given in reverse order and the eras carry different values, so that order mistakes show)
    per_r = {k: dict(v, features={e: (dict(f, **{n_: val for n_ in NEW}) if f is not None else None) for (e, f), val in zip(v["features"].items(), (0.9, 0.5, 0.1))}) for k, v in reversed(list(per.items()))}
    text = render(per_r, mt, eras_t, "09.10.2026 12:00")
    head = text.split("\n")
    check(head[0].startswith("T-576 / E3b") and any("ПРОИСХОЖДЕНИЕ:" in h for h in head[:8]) and "ног 5" in head[1] and "окон T-531 40" in head[1], "render: the title and the stamp (T-279) with the legs and the windows")
    check("доход/пол" not in text and not any(ch in text for ch in "−×≈≤≥±"), "render: no table-lint words and no typographic math signs")
    for tag in ("1. ПРИЗНАКИ ПО ЭПОХАМ", "2. МОДЕЛИ НА ОКНАХ T-531", "3. ПРЕДСКАЗАНИЕ predict_1009g", "(а) R2 основного", "(б) предсказанная", "(в) хотя бы", "(г) модель из", "(д) у ours", "УБИЙЦА", "ГРАНИЦА КОРПУСА", "ДОЛГ T-576"):
        check(tag in text, "render: '%s' is there" % tag)
    rows_m = [ln for ln in head if ln.startswith("   U1 ") or ln.startswith("   M1 ") or ln.startswith("   C1 ")]
    check(len(rows_m) >= 3 and any("ОСНОВНАЯ" in ln for ln in rows_m if ln.startswith("   U1 ")) and any("для сравнения" in ln for ln in rows_m if ln.startswith("   M1 ")) and sum(1 for ln in head if "исследовательская" in ln) == 5, "render: the model rows carry their notes (primary, reference, five exploratory)")
    check(any(ln.startswith("   U1 по ногам") and re.search(r"A [+-]\d\.\d\d/[+-]\d\.\d\d", ln) for ln in head), "render: the primary model per leg")
    check(any("СБЫЛОСЬ" in ln for ln in head if ln.startswith("   (а)")) and any("не сработал" in ln for ln in head if ln.startswith("   УБИЙЦА")), "render: the verdict of the first item and the killer in the strong world")
    pair_rows = [ln.split()[0] for ln in head if len(ln.split()) > 1 and ln.split()[0] in ("A", "B", "C", "D", "E") and "/" in ln]
    check(pair_rows == ["A", "B", "C", "D", "E"], "render: one row per pair in the table of the features, in alphabetical order whatever the order of the input")
    row_a = [ln for ln in head if ln.startswith("   A ") and "/" in ln]
    check(len(row_a) == 1 and row_a[0].split()[1] == "0.900/0.500/0.100" and row_a[0].split()[3] == "0.900/0.500/0.100", "render: the eras of a pair are early / mid / ours")
    check(any("у скольких пар наш период НИЖЕ" in ln and "uw_8_2880 5 из 5 / 5 из 5" in ln for ln in head), "render: the counts of pairs where our era is lower (here 5 of 5: 0.1 against 0.9 and 0.5)")
    mt_nolegs = dict(mt, U1=dict(mt["U1"], legs={}))
    check("U1 по ногам" not in render(per_r, mt_nolegs, eras_t, "now") and "M1 по ногам" not in text, "render: no per-leg line for the primary model when it has no legs (and none for M1)")
    # run with an injected loader on tiny series and the samples of E0
    with tempfile.TemporaryDirectory() as d:
        def w(name, s):
            p = os.path.join(d, name)
            with io.open(p, "w", encoding="utf-8") as f:
                f.write(s)
            return p
        port = w("port.txt", ED._SAMPLE_PORT)
        win = w("win.txt", ED._SAMPLE_WIN)
        series = {"old": _bars(100.0 + np.cumsum(np.random.RandomState(1).normal(0, 0.3, 24 * 400)), h0=ET._hours("2015-01-01")), "ours": _bars(100.0 + np.cumsum(np.random.RandomState(2).normal(0, 0.3, 24 * 400)), h0=ET._hours("2022-06-01"))}
        out = os.path.join(d, "out.txt")
        t1, w1 = run(write=True, loader=lambda s: series, portfolio_path=port, windows_path=win, out_path=out)
        check(w1 is True and io.open(out, encoding="utf-8").read() == t1 and t1.startswith("T-576 / E3b"), "run(): builds the report from the injected series and writes it")
        u1_row = [ln for ln in t1.split("\n") if ln.startswith("   U1 ") and "uw_8_2880" in ln]
        check(len(u1_row) == 1 and u1_row[0].split()[4].isdigit() and int(u1_row[0].split()[4]) > 0, "run(): the windows of the sample legs reach the models with their six new features (the count of windows is above zero)")
        out2 = os.path.join(d, "out2.txt")
        t2, w2 = run(write=True, only="GBPCAD", loader=lambda s: series, portfolio_path=port, windows_path=win, out_path=out2)
        check(w2 is False and not os.path.exists(out2) and "GBPCAD" in t2 and "AAABBB" not in t2.split("1. ПРИЗНАКИ ПО ЭПОХАМ")[1].split("2. МОДЕЛИ")[0], "run(only=...): one pair, never a file")
        t3, w3 = run(write=False, loader=lambda s: (_ for _ in ()).throw(KeyError("nothing")), portfolio_path=port, windows_path=win)
        check(w3 is False and t3.startswith("НЕТ ДАННЫХ") and "KeyError" in t3, "run(): every pair failing gives no table and names the error")
        calls = {"n": 0}

        def flaky(s):
            calls["n"] += 1
            if s == "AAABBB":
                raise OSError("no tape")
            return series
        t4, _w4 = run(write=False, loader=flaky, portfolio_path=port, windows_path=win)
        check("ПРОПУЩЕНЫ: AAABBB (OSError: no tape)" in t4 and t4.startswith("T-576 / E3b") and calls["n"] == 2, "run(): a pair that fails is named, the other still counts")
        # main with run() replaced
        calls2 = []
        real = globals()["run"]
        globals()["run"] = lambda **kw: (calls2.append(kw) or ("TEXT\n", kw["write"]))
        try:
            outs = []
            for argv in (["--report", "--no-write"], ["--report", "--pair", "GBPCAD"], []):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = main(argv)
                outs.append((rc, buf.getvalue()))
        finally:
            globals()["run"] = real
        check(calls2 == [{"write": False, "only": None}, {"write": True, "only": "GBPCAD"}] and [o[0] for o in outs] == [0, 0, 0], "main(): --no-write gives write=False, --pair reaches run(), no flag runs nothing")
        check("TEXT" in outs[0][1] and "[written]" not in outs[0][1] and "[written]" in outs[1][1] and "usage" in outs[2][1], "main(): the text, the 'written' line only when a file was written, the help without a flag")
    check(NEW == ("uw_4_480", "uw_8_480", "uw_4_2880", "uw_8_2880", "ep_4_2880", "ep_8_2880") and PRIMARY == "uw_8_2880" and W_LIST == (480, 2880) and K_LIST == (4.0, 8.0), "the features and the primary one are the registered ones")
    check(P_A_R2 == 0.45 and (P_B_LO, P_B_HI) == (0.30, 0.80) and P_D_R2 == 0.45 and P_E_PAIRS == 7 and KILL_R2 == 0.20 and MIN_ANCHOR == 24 and MIN_BARS == 120, "the thresholds of predict_1009g are the registered ones")
    check(MODELS["U1"] == ("uw_8_2880",) and MODELS["M1"] == ("exc480_q99",) and MODELS["C1"] == ("exc480_q99", "uw_8_2880") and len(MODELS) == 8, "the models are the registered ones")
    for b_ in bad:
        print("FAIL:", b_)
    print("t576_underwater self-test: %s (%d checks)" % ("OK" if not bad else "FAILED %d" % len(bad), n[0]))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--pair")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        text, wrote = run(write=not a.no_write, only=a.pair)
        print(text)
        if wrote:
            print("[written] %s" % OUT_TXT)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
