#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-576 / E5: THE SHARES TABLE (09.10.2026). ZERO engine runs and no tick cache: the FINISHED reports of E0 (T-508, T-531), E1, E2 and E3 are parsed and never recomputed; the tape control
comes from FINDINGS T-414.1 / T-470.1 (constants below, with their source). If a source report changes, run this again.

QUESTION (the operator, 09.10 00:2x): the small floor of our era is made of fitting, shocks, the regime of the market and the tape - what are the SHARES? Every instrument measures ONE SLICE of the
same quantity, the log of (floor of the champion in an old era / floor of the champion in ours), so the shares need not add up, and what is left after them is a result, not a rounding error.

SENSITIVITY (section 4b): when the E3b report exists (scripts/t576_underwater.py), the same sums are printed with the regime taken from its primary model U1 (time under water) instead of M1; the prediction
below is still judged on M1, the model of the shares as registered.

THE SHARES (all as a fraction of that log gap, per leg, then the median over the legs):
    fitting    E1 table 4, 'share A' (the gap of the champions minus the gap of the UNSELECTED settings) and 'share B' (the premium of the campaign pool)
    shock      E2: 1 - ln(floor before the largest episode in the old era / same in ours) / log gap; the part of the gap that goes away when the biggest episode is cut off on both sides
    regime     E3: the model M1 (exc480_q99, leg held out) predicts this fraction of the change of ln floor of ours against the old windows; per leg predicted / actual, pooled = sum / sum
    tape       FINDINGS T-414.1 / T-470.1: the SAME champion on the Dukascopy tape against the Robo tape on 2022-06..2026-07; ln(1 + floor change) / log gap, only the legs that have the control

RESOLUTION OF predict_1009f (written 09.10 AFTER E1-E3 were read, so it is NOT an independent test - the registry says so): the four shares of the EARLY era (fitting = median of share A; shock, regime,
tape as above; a negative share counts as 0). The LARGEST of them is the answer; 'no dominant share' = every share <= 0.40; the UNEXPLAINED part = 1 - their sum. The prediction did not leave room
for an unexplained part: that is the miss to name with a number.

    python -X utf8 scripts/t576_attribution.py --report [--no-write]   # print; docs/reports/T576_attribution.txt unless --no-write
    python -X utf8 scripts/t576_attribution.py --self-test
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import era_decomposition as ED                                                               # noqa: E402
import t576_selection_share as E1                                                            # noqa: E402

SRC_E1 = os.path.join(ROOT, "docs", "reports", "T576_selection_share.txt")
SRC_E2 = os.path.join(ROOT, "docs", "reports", "T576_floor_path.txt")
SRC_E3 = os.path.join(ROOT, "docs", "reports", "T576_regime_profile.txt")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T576_attribution.txt")
OLD = ("early", "mid")
MIN_LN = E1.MIN_LN                  # the smallest log gap that has a share (the same bar as E1)
DOMINANT = 0.40                     # a share above it dominates (predict_1009f)
PREDICTED = (("подгонка", 0.35), ("потрясение", 0.30), ("режим", 0.20), ("лента", 0.05), ("нет доминирующей", 0.10))
# The tape control, FINDINGS T-414.1 / T-470.1 (docs/findings_archive/2026-09.md): the floor of the SAME champion on the Dukascopy tape against the Robo tape, 2022-06..2026-07, as a fraction.
TAPE_FLOOR = {"AUDCAD": 0.413, "USDJPY": 0.068, "GBPCHF": -0.015}
TAPE_REF = {"EURUSD": 0.083}        # in the control but not among the nine legs: shown, never counted
TAPE_SRC = "FINDINGS T-414.1 и T-470.1"

_T = r"(-|-?\d+\.\d+)"
_RE_E1 = re.compile(r"^\s+([A-Z]{6})\s+(early|mid)\s+" + r"\s+".join([_T] * 10) + r"\s*$")
_RE_E2 = re.compile(r"^\s+([A-Z]{6})\s+(early|mid|ours)\s+([\d.]+)\s+(\d+(?: \d{3})*)\s+(\d{4}-\d{2}-\d{2})\s+.*?\s(\d{4}-\d{2}-\d{2}\.\.\d{4}-\d{2}-\d{2})\s+(\d+(?: \d{3})*)\s+([\d.]+)\s+([\d.]+)\s")
_RE_E3_MODEL = re.compile(r"^\s+(M\w*)\s+(.*?)\s{2,}(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(до счёта|после мини-прогона)\s*$")
_RE_E3_LEG = re.compile(r"([A-Z]{6}) ([+-]?\d+\.\d+)/([+-]?\d+\.\d+)")
_RE_T531_OURS = re.compile(r"^\s+([A-Z]{6})\s+(\d+) \|")
_RE_E3B_MODEL = re.compile(r"^\s+(M1|U\d|C1)\s+(\S+)\s+(-?\d+\.\d+|-)\s+(-?\d+\.\d+|-)\s+(\d+)\s+(.*)$")
SRC_E3B = os.path.join(ROOT, "docs", "reports", "T576_underwater.txt")
E3B_MODEL = "U1"                    # the primary model of E3b, written into the registry before the count (predict_1009g)


# ---------------------------------------------------------------------------------------------------------------- parsing
def _num(tok: str):
    return None if tok == "-" else float(tok)


def _between(text: str, start: str, stop: str) -> list:
    """The lines of the section that begins with `start` and ends before the line that begins with `stop` (the end of the text when there is none)."""
    out, on = [], False
    for ln in text.split("\n"):
        if not on:
            on = ln.startswith(start)
            continue
        if ln.startswith(stop):
            break
        out.append(ln)
    return out


def parse_e1(text: str) -> dict:
    """{(pair, old era): {gap_ratio, era_ratio, fit_ratio, sh_a_ratio, sh_b_ratio, gap_lf, era_lf, fit_lf, sh_a_lf, sh_b_lf}} from table 4 of the E1 report (None where the report prints '-')."""
    keys = ("gap_ratio", "era_ratio", "fit_ratio", "sh_a_ratio", "sh_b_ratio", "gap_lf", "era_lf", "fit_lf", "sh_a_lf", "sh_b_lf")
    out = {}
    for ln in _between(text, "4. РАЗРЫВ ЧЕМПИОНА", "5. "):
        m = _RE_E1.match(ln)
        if m:
            out[(m.group(1), m.group(2))] = dict(zip(keys, (_num(m.group(i)) for i in range(3, 13))))
    return out


def parse_e2(text: str) -> dict:
    """{(leg, era): {floor, pre}}: the floor of the window and the floor BEFORE its largest episode (table 2 of the E2 report; thousands are written with a space)."""
    out = {}
    for ln in _between(text, "2. ПОЛ ПО ЭПИЗОДАМ", "3. "):
        m = _RE_E2.match(ln)
        if m:
            out[(m.group(1), m.group(2))] = {"floor": int(m.group(4).replace(" ", "")), "pre": int(m.group(7).replace(" ", ""))}
    return out


def parse_e3(text: str) -> dict:
    """{models: {name: {feats, r2, share, when}}, legs: {leg: (predicted, actual)}} from part B of the E3 report."""
    models, legs = {}, {}
    for ln in text.split("\n"):
        m = _RE_E3_MODEL.match(ln)
        if m:
            models[m.group(1)] = {"feats": m.group(2), "r2": float(m.group(3)), "share": float(m.group(4)), "when": m.group(5)}
        elif ln.startswith("   M1 по ногам"):
            for g in _RE_E3_LEG.finditer(ln):
                legs[g.group(1)] = (float(g.group(2)), float(g.group(3)))
    return {"models": models, "legs": legs}


def parse_t531_ours(text: str) -> dict:
    """{leg: floor of OUR era} from the table 'ЦЕНА КАПИТАЛА' of the T-531 report (the floor of the 2022-2026 champion that T-531 itself used), read until the first blank line after the rows."""
    out, on = {}, False
    for ln in text.split("\n"):
        if ln.startswith("ЦЕНА КАПИТАЛА"):
            on = True
            continue
        if not on:
            continue
        m = _RE_T531_OURS.match(ln)
        if m:
            out[m.group(1)] = int(m.group(2))
        elif out and not ln.strip():
            break
    return out


def ours_consistency(ours_legs: dict, t531_ours: dict) -> list:
    """[(leg, relative difference T-531 against T-508)] over the legs both tables have, largest absolute difference first."""
    rows = [(leg, (t531_ours[leg] - ours_legs[leg]["floor"]) / ours_legs[leg]["floor"]) for leg in sorted(t531_ours) if leg in ours_legs and ours_legs[leg]["floor"] > 0]
    return sorted(rows, key=lambda r: -abs(r[1]))                                  # rank:ok - a consistency table, nothing is selected by it


def parse_e3b(text: str) -> dict:
    """{models: {name: {feats, r2, share, n}}, legs: {leg: (predicted, actual)}} from the E3b report (time under water): the model table and the per-leg line of the primary model U1."""
    models, legs = {}, {}
    for ln in text.split("\n"):
        m = _RE_E3B_MODEL.match(ln)
        if m:
            models[m.group(1)] = {"feats": m.group(2), "r2": _num(m.group(3)), "share": _num(m.group(4)), "n": int(m.group(5))}
        elif ln.startswith("   %s по ногам" % E3B_MODEL):
            for g in _RE_E3_LEG.finditer(ln):
                legs[g.group(1)] = (float(g.group(2)), float(g.group(3)))
    return {"models": models, "legs": legs}


# ---------------------------------------------------------------------------------------------------------------- the shares
def shock_share(f_old: float, pre_old: float, f_ours: float, pre_ours: float):
    """1 - ln(pre_old / pre_ours) / ln(f_old / f_ours); None for a non-positive number or a gap too small to share."""
    if min(f_old, pre_old, f_ours, pre_ours) <= 0:
        return None
    gap = math.log(f_old / f_ours)
    if gap <= MIN_LN:
        return None
    return 1.0 - math.log(pre_old / pre_ours) / gap


def regime_share(pred, fact):
    """Predicted / actual change of ln floor of ours against the old windows of the leg; None when the actual change is zero or missing."""
    if pred is None or fact is None or fact == 0:
        return None
    return pred / fact


def tape_share(x, gap):
    """ln(1 + x) / gap: the part of the gap that the tape explains when the old tape gives a floor higher by the fraction x on the same dates."""
    if x is None or gap is None or gap <= MIN_LN or x <= -1.0:
        return None
    return math.log1p(x) / gap


def legs_rows(era: str, e1: dict, e2: dict, e3: dict, tape: dict) -> list:
    """One row per leg that has a champion in `era` and in ours: the log gap and the five shares."""
    rows = []
    for (sym, e), g in sorted(e1.items()):
        if e != era or g["gap_lf"] is None:
            continue
        old, ours = e2.get((sym, era)), e2.get((sym, "ours"))
        shock = shock_share(old["floor"], old["pre"], ours["floor"], ours["pre"]) if old and ours else None
        pred, fact = e3["legs"].get(sym, (None, None))
        rows.append({"leg": sym, "gap": g["gap_lf"], "fit_a": g["sh_a_lf"], "fit_b": g["sh_b_lf"], "shock": shock,
                     "regime": regime_share(pred, fact), "tape": tape_share(tape.get(sym), g["gap_lf"])})
    return rows


def column(rows: list, key: str) -> dict:
    """Median, min, max and the number of legs of a column (None where no leg has the share)."""
    v = [r[key] for r in rows if r[key] is not None]
    if not v:
        return {"med": None, "lo": None, "hi": None, "n": 0}
    return {"med": statistics.median(v), "lo": min(v), "hi": max(v), "n": len(v)}


def summarise(rows: list, regime_pooled) -> dict:
    """The columns of the shares table plus the pooled share of the regime model."""
    out = {k: column(rows, k) for k in ("gap", "fit_a", "fit_b", "shock", "regime", "tape")}
    out["regime_pooled"] = regime_pooled
    return out


def split(summ: dict) -> dict:
    """The four shares of one era under both methods of fitting, a negative share clipped at 0, and what is left. None share = not measured (counts as 0, and is named)."""
    def clip(v):
        return None if v is None else max(0.0, v)
    parts = {"подгонка A": clip(summ["fit_a"]["med"]), "подгонка B": clip(summ["fit_b"]["med"]), "потрясение": clip(summ["shock"]["med"]),
             "режим": clip(summ["regime_pooled"]), "лента": clip(summ["tape"]["med"])}
    out = {"parts": parts}
    for tag in ("A", "B"):
        used = [parts["подгонка " + tag], parts["потрясение"], parts["режим"], parts["лента"]]
        out["sum_" + tag] = sum(v for v in used if v is not None)
        out["left_" + tag] = 1.0 - out["sum_" + tag]
    return out


def split_raw(summ: dict) -> dict:
    """The same sums as split() with NO clipping: a negative share stays negative (a negative shock then widens what is left instead of being thrown away)."""
    out = {}
    for tag, key in (("A", "fit_a"), ("B", "fit_b")):
        used = [summ[key]["med"], summ["shock"]["med"], summ["regime_pooled"], summ["tape"]["med"]]
        out["sum_" + tag] = sum(v for v in used if v is not None)
        out["left_" + tag] = 1.0 - out["sum_" + tag]
    return out


def left_of(*parts) -> tuple:
    """(sum, left) of the parts, a negative part counted as 0 and a missing part as 0."""
    s = sum(max(0.0, v) for v in parts if v is not None)
    return s, 1.0 - s


def pooled_by_gap(rows: list, preds: dict) -> dict:
    """The gap-weighted aggregator: every share is the sum of the contributions of the legs over the sum of their ln gaps (legs with a gap above MIN_LN), so a leg with a big gap weighs more; the regime of the
    era is MINUS the sum of the predicted changes over the sum of the gaps of the SAME era (E3 and E3b predict the change against the mean of all old windows of the leg). A share with no leg is None."""
    use = [r for r in rows if r["gap"] is not None and r["gap"] > MIN_LN]

    def w(key):
        sel = [r for r in use if r[key] is not None]
        return (sum(r[key] * r["gap"] for r in sel) / sum(r["gap"] for r in sel)) if sel else None
    reg = [r for r in use if r["leg"] in preds]
    return {"n": len(use), "gap": sum(r["gap"] for r in use), "fit_a": w("fit_a"), "fit_b": w("fit_b"), "shock": w("shock"), "tape": w("tape"),
            "regime": (-sum(preds[r["leg"]] for r in reg) / sum(r["gap"] for r in reg)) if reg else None}


def judge(summ_early: dict) -> dict:
    """predict_1009f on the early era, method A (the rule is in the docstring)."""
    sp = split(summ_early)["parts"]
    shares = {"подгонка": sp["подгонка A"], "потрясение": sp["потрясение"], "режим": sp["режим"], "лента": sp["лента"]}
    known = {k: v for k, v in shares.items() if v is not None}
    largest = max(known, key=known.get) if known else None                     # rank:ok - the largest share is REPORTED, nothing is selected by it
    dominant = sorted(k for k, v in known.items() if v > DOMINANT)
    items = {k: (largest == k) for k in shares}
    items["нет доминирующей"] = not dominant
    return {"shares": shares, "largest": largest, "dominant": dominant, "items": items, "left": split(summ_early)["left_A"]}


# ---------------------------------------------------------------------------------------------------------------- ours against every old window
def window_table(windows: list, ours_legs: dict, ours_years: float) -> list:
    """Per leg: the old windows of T-531 against the one window of ours (floor, yearly ratio, income per year, cycles); counts of the windows that are as good as ours."""
    rows = []
    for leg in sorted(ours_legs):
        ws = [w for w in windows if w["leg"] == leg]
        if not ws:
            continue
        o = ours_legs[leg]
        floors = [w["floor"] for w in ws]
        ratios = [w["ratio"] for w in ws]
        rows.append({"leg": leg, "n": len(ws), "floor_ours": o["floor"], "floor_min": min(floors), "floor_med": statistics.median(floors), "floor_q90": E1.quantile(floors, 0.9),
                     "n_floor_le": sum(1 for f in floors if f <= o["floor"]),
                     "ratio_ours": o["ratio"], "ratio_med": statistics.median(ratios), "ratio_max": max(ratios), "n_ratio_ge": sum(1 for r in ratios if r >= o["ratio"]),
                     "inc_ours": o["income"] / ours_years, "inc_med": statistics.median(w["income"] / w["years"] for w in ws),
                     "cyc_ours": o["cycles"], "cyc_med": statistics.median(w["trades"] for w in ws)})
    return rows


# ---------------------------------------------------------------------------------------------------------------- render
def _f(v, spec="%.2f", none="-"):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return none
    return spec % (round(v, 9) + 0.0)


def _n(v) -> str:
    return "{:,.0f}".format(v).replace(",", " ")


def _share_table(era: str, rows: list, cycles: dict) -> list:
    L = ["   нога     ln разрыв пола  подгонка A  подгонка B  потрясение  режим M1  лента   циклов %s / ours" % era]
    for r in rows:
        c = cycles.get(r["leg"])
        L.append("   %-8s %14s  %10s  %10s  %10s  %8s  %6s   %s" % (r["leg"], _f(r["gap"], "%.3f"), _f(r["fit_a"]), _f(r["fit_b"]), _f(r["shock"]), _f(r["regime"]), _f(r["tape"]),
                                                                   ("%s / %s" % (_n(c[0]), _n(c[1]))) if c else "-"))
    return L


def _summary_table(era: str, summ: dict) -> list:
    sp = split(summ)
    L = ["   доля                                      медиана по ногам   от       до       ног"]
    names = (("подгонка A (чемпион против неотобранных)", "fit_a"), ("подгонка B (премия пула кампании)", "fit_b"), ("потрясение (пол до главного эпизода)", "shock"),
             ("режим, по ногам (M1: предсказано / факт)", "regime"), ("лента (Dukascopy против Робо)", "tape"))
    for name, key in names:
        c = summ[key]
        L.append("   %-44s %8s   %7s  %7s  %3d" % (name, _f(c["med"]), _f(c["lo"]), _f(c["hi"]), c["n"]))
    L.append("   %-44s %8s   (сумма предсказанных / сумма фактических по всем ногам; лента: %s)" % ("режим, общая доля M1", _f(summ["regime_pooled"]), TAPE_SRC))
    L.append("   %-44s %8s   (подгонка A + потрясение + режим + лента, отрицательные доли как 0)" % ("сумма измеренного, метод A", _f(sp["sum_A"])))
    L.append("   %-44s %8s   (то же с подгонкой B)" % ("сумма измеренного, метод B", _f(sp["sum_B"])))
    L.append("   %-44s %8s   - то, что ни один из приборов не назвал" % ("НЕ ОБЪЯСНЕНО, метод A", _f(sp["left_A"])))
    L.append("   %-44s %8s" % ("НЕ ОБЪЯСНЕНО, метод B", _f(sp["left_B"])))
    raw = split_raw(summ)
    L.append("   %-44s %8s   (то же БЕЗ обнуления отрицательных долей: отрицательное потрясение не выбрасывается; метод B %s)" % ("НЕ ОБЪЯСНЕНО без обнуления, метод A", _f(raw["left_A"]), _f(raw["left_B"])))
    return L


def pooled_lines(rows: dict, e3: dict, e3b) -> list:
    """Section 4c: the same shares by the gap-weighted aggregator, the regime of both models against the gap of the SAME era; empty when no model has legs."""
    sources = [("M1", e3), ("U1", e3b)]
    L = []
    for era in OLD:
        res = [(tag, pooled_by_gap(rows[era], {leg: pr[0] for leg, pr in src["legs"].items()})) for tag, src in sources if src is not None and src["legs"]]
        if not res:
            continue
        p0 = res[0][1]
        L.append("   --- %s --- ног %d, сумма ln разрывов %s; подгонка A %s, B %s; потрясение %s; лента %s" % (era, p0["n"], _f(p0["gap"], "%.3f"), _f(p0["fit_a"]), _f(p0["fit_b"]), _f(p0["shock"]), _f(p0["tape"])))
        for tag, p in res:
            sa, la = left_of(p["fit_a"], p["shock"], p["regime"], p["tape"])
            sb, lb = left_of(p["fit_b"], p["shock"], p["regime"], p["tape"])
            L.append("   режим %s %s; сумма измеренного A %s, B %s; НЕ ОБЪЯСНЕНО A %s, B %s" % (tag, _f(p["regime"]), _f(sa), _f(sb), _f(la), _f(lb)))
    if not L:
        return []
    return ["4c. ТОТ ЖЕ СЧЁТ, ВЗВЕШЕННЫЙ РАЗРЫВОМ: доля = сумма вкладов по ногам / сумма ln разрывов этих ног (нога с большим разрывом весит больше); режим = минус сумма предсказанных изменений / сумма ln разрывов ЭТОЙ эпохи"] + L + [""]


def sensitivity_lines(summ: dict, e1: dict, e2: dict, e3: dict, e3b: dict) -> list:
    """Section 4b: the same sums with the regime taken from the primary model of E3b (time under water) instead of M1 of E3; empty when E3b has no model or no share."""
    u1 = e3b["models"].get(E3B_MODEL) if e3b else None
    if not u1 or u1["share"] is None or not e3b["legs"]:
        return []
    m1 = e3["models"].get("M1", {})
    L = ["4b. ЧУВСТВИТЕЛЬНОСТЬ К МОДЕЛИ РЕЖИМА: время под водой (E3b, %s: %s) вместо хвоста хода (M1 из E3); предсказание predict_1009f разбирается по M1" % (E3B_MODEL, u1["feats"]),
         "   режим, общая доля: M1 %s (R2 %s); %s %s (R2 %s)" % (_f(m1.get("share")), _f(m1.get("r2")), E3B_MODEL, _f(u1["share"]), _f(u1["r2"]))]
    for era in OLD:
        col = column(legs_rows(era, e1, e2, {"models": {}, "legs": e3b["legs"]}, TAPE_FLOOR), "regime")
        s_u1 = dict(summ[era], regime_pooled=u1["share"])
        sp, raw = split(s_u1), split_raw(s_u1)
        L.append("   --- %s --- режим по ногам: медиана %s (от %s до %s, ног %d); сумма измеренного A %s, B %s; НЕ ОБЪЯСНЕНО A %s, B %s; без обнуления отрицательных долей A %s, B %s" % (
            era, _f(col["med"]), _f(col["lo"]), _f(col["hi"]), col["n"], _f(sp["sum_A"]), _f(sp["sum_B"]), _f(sp["left_A"]), _f(sp["left_B"]), _f(raw["left_A"]), _f(raw["left_B"])))
    L.append("")
    return L


def render(eras: dict, windows: list, e1: dict, e2: dict, e3: dict, now: str, e3b=None, t531_ours=None) -> str:
    from provenance import stamp
    ours = eras[ED.OURS]
    rows = {era: legs_rows(era, e1, e2, e3, TAPE_FLOOR) for era in OLD}
    pooled = e3["models"].get("M1", {}).get("share")
    summ = {era: summarise(rows[era], pooled) for era in OLD}
    J = judge(summ["early"])
    wt = window_table(windows, ours["legs"], ours["years"])
    n_legs = len({r["leg"] for era in OLD for r in rows[era]})
    cyc = {era: {leg: (eras[era]["legs"][leg]["cycles"], ours["legs"][leg]["cycles"]) for leg in eras[era]["legs"] if leg in ours["legs"]} for era in OLD if era in eras}
    L = ["T-576 / E5: СВЕДЕНИЕ ДОЛЕЙ - ИЗ ЧЕГО СКЛАДЫВАЕТСЯ РАЗРЫВ ПОЛА МЕЖДУ НАШЕЙ ЭПОХОЙ И СТАРЫМИ (scripts/t576_attribution.py --report, %s)" % now,
         stamp(profile="нет (разбор готовых отчётов E0-E3 и констант ленты из %s, прогонов движка не было)" % TAPE_SRC, units={"ног": n_legs, "эпох": 3, "окон T-531": len(windows)},
               window="2010-05-20..2026-07-15", source="docs/reports/T576_selection_share.txt, docs/reports/T576_floor_path.txt, docs/reports/T576_regime_profile.txt, "
                                                       "docs/reports/T508_portfolio_duka9.txt, docs/reports/T531_rolling_floor.txt" + (", docs/reports/T576_underwater.txt" if e3b else "")),
         "",
         "ВОПРОС ОПЕРАТОРА (09.10): малый пол нашей эпохи складывается, по-видимому, из трёх вещей (подгонка, потрясения, режим рынка), и их доли неизвестны. Четвёртая - лента и издержки.",
         "Каждый прибор E0-E3 меряет ОДИН срез одной и той же величины: логарифма отношения пола чемпиона в старой эпохе к полу чемпиона в нашей. Поэтому доли не обязаны давать 100%, и остаток - результат.",
         ""]
    p = {e: eras[e]["portfolio"] for e in ED.ERA_ORDER if e in eras}
    L.append("1. ЧТО ОБЪЯСНЯЕМ: ПОРТФЕЛЬ ДЕВЯТИ ЧЕМПИОНОВ, ОДИН СЧЁТ (E0)")
    for e in OLD:
        if e in p:
            L.append("   %-6s пол %s против %s у ours: в %.2f раза выше, ln = %.3f; циклов %s против %s" % (e, _n(p[e]["floor"]), _n(p[ED.OURS]["floor"]), p[e]["floor"] / p[ED.OURS]["floor"],
                                                                                                 math.log(p[e]["floor"] / p[ED.OURS]["floor"]), _n(p[e]["cycles"]), _n(p[ED.OURS]["cycles"])))
    L.append("")
    for k, era in enumerate(OLD, start=2):
        L.append("%d. ДОЛИ ПО НОГАМ, %s ПРОТИВ OURS (доля от ln разрыва пола чемпиона; '-' - нет измерения или разрыв меньше порога %.3f)" % (k, era.upper(), MIN_LN))
        L += _share_table(era, rows[era], cyc.get(era, {}))
        L.append("")
    L.append("4. СВОДКА ДОЛЕЙ (медианы по ногам; пары зависимы, поэтому не десять наблюдений)")
    for era in OLD:
        L.append("   --- %s ---" % era)
        L += _summary_table(era, summ[era])
    L.append("")
    L += sensitivity_lines(summ, e1, e2, e3, e3b)
    L += pooled_lines(rows, e3, e3b)
    L.append("5. OURS ПРОТИВ КАЖДОГО СТАРОГО ОКНА T-531 (окна по 4.1 года с чистого счёта, лента Dukascopy; чемпион подобран на ours: для ours он внутри выборки, для старых окон вне)")
    L.append("   нога     окон  пол ours  пол окон: мин / медиана / q90   окон с полом <= ours  отношение ours  окон: медиана / макс  окон с отношением >= ours  циклов ours / медиана окон")
    for r in wt:
        L.append("   %-8s %4d  %8s  %9s / %7s / %7s  %20d  %14s  %10s / %5s  %24d  %10s / %s" % (r["leg"], r["n"], _n(r["floor_ours"]), _n(r["floor_min"]), _n(r["floor_med"]), _n(r["floor_q90"]),
                                                                                                r["n_floor_le"], _f(r["ratio_ours"]), _f(r["ratio_med"]), _f(r["ratio_max"]), r["n_ratio_ge"],
                                                                                                _n(r["cyc_ours"]), _n(r["cyc_med"])))
    below = [r["leg"] for r in wt if r["n_floor_le"] == 0]
    top = [r["leg"] for r in wt if r["n_ratio_ge"] == 0]
    L.append("   пол ours ниже КАЖДОГО старого окна у %d ног из %d (%s); отношение ours выше КАЖДОГО старого окна у %d из %d (%s)" % (len(below), len(wt), ", ".join(below) or "-", len(top), len(wt), ", ".join(top) or "-"))
    cons = ours_consistency(ours["legs"], t531_ours or {})
    if cons:
        L.append("   пол ours в T-508 и в таблице 'цена капитала' T-531 (разные прогоны одной настройки): наибольшее расхождение %+.1f%% у %s, у остальных %d ног до %.1f%% по модулю" % (
            100 * cons[0][1], cons[0][0], len(cons) - 1, 100 * (max(abs(r[1]) for r in cons[1:]) if len(cons) > 1 else 0.0)))
    L.append("")
    L.append("6. ПРЕДСКАЗАНИЕ predict_1009f (записано 09.10 до счёта E1-E3; правило разбора записано ПОСЛЕ их чтения - это не независимая проверка)")
    for name, prob in PREDICTED:
        L.append("   %-18s ждали %2d%%: %s" % (name, round(100 * prob), "СБЫЛОСЬ" if J["items"].get(name) else "ПРОМАХ"))
    L.append("   наибольшая из долей: %s (%s); доминирующих (выше %.2f): %s; НЕ ОБЪЯСНЕНО %s: предсказание не оставляло места для остатка - это промах по числу" % (
        J["largest"] or "-", _f(J["shares"].get(J["largest"])) if J["largest"] else "-", DOMINANT, ", ".join(J["dominant"]) or "нет", _f(J["left"])))
    L.append("")
    L.append("7. МЕТРИКИ, КОТОРЫЕ ПОЯВИЛИСЬ ПОПУТНО И СТОИТ ПЕЧАТАТЬ В ОТЧЁТАХ ЧЕМПИОНОВ")
    L.append("   * процентиль чемпиона среди неотобранных настроек той же эпохи (E1, таблица 3) - прямая мера подгонки;")
    L.append("   * пол ДО главного эпизода и доля главного эпизода в полу (E2, таблица 2) - отличает 'плохую погоду' от 'одного удара';")
    L.append("   * глубокие циклы (не мельче 8 колена) в год (E2, таблица 4) - частота дорогих событий независимо от того, чем они кончились;")
    L.append("   * хвост хода на 480 часов в единицах суточного размаха и в единицах скользящей волатильности (E3); R2 модели M1 (хвост хода на 480 часов) с выбрасыванием ноги: %s;" % _f(e3["models"].get("M1", {}).get("r2")))
    L.append("   * место пола ours среди всех окон T-531 (таблица 5) - ответ на вопрос 'самая лучшая эпоха?' одной строкой на ногу.")
    L.append("")
    L.append("ЧИТАТЬ ТАК. Доля = какая часть ln разрыва пола приходится на причину по этому прибору. Подгонка A считает всё, что чемпион сверх неотобранных, подгонкой; B - только премию пула кампании. Потрясение - часть разрыва,")
    L.append("которая уходит, если у обеих эпох отрезать самый большой эпизод роста пола: отрицательная доля значит, что отрезание РАСШИРЯЕТ разрыв. Режим - доля, которую внеивыборочная модель по признакам движения цены")
    L.append("предсказывает для ours против старых окон. Лента - сколько разрыва даёт ТОЛЬКО замена ленты Робо на Dukascopy для того же чемпиона и тех же дат (три ноги из девяти).")
    L.append("ОПРЕДЕЛЕНИЯ, КОТОРЫЕ СТОИТ ПОМНИТЬ (замечания независимой сверки 09.10): потрясение определено УСЕЧЕНИЕМ окна перед главным эпизодом (всё после него отбрасывается), а не вычитанием его вклада; предсказанное режимом")
    L.append("изменение отсчитано от среднего по ВСЕМ старым окнам ноги (включая старты 2008-2009), а не от early или mid, поэтому раздел 4 даёт одну и ту же долю режима для обеих эпох, а раздел 4c пересчитывает её против разрыва именно этой")
    L.append("эпохи; медиана по ногам, сумма ln разрывов (4c) и отрицательное потрясение, оставленное как есть, - три способа счёта одного и того же: диапазон не объяснённого по ним и есть неопределённость.")
    L.append("ГРАНИЦА КОРПУСА: независимых кусков истории около четырёх (early, две половины mid, ours): будь они обмениваемы, вероятность, что именно ours окажется лучшим по полу у одной ноги, была бы 1/4, и 'ours лучше всех")
    L.append("старых окон' не доказывает свойство стратегии; ноги связаны общими валютами, девять ног - не девять наблюдений; чемпион подобран на ours, на старых окнах он вне выборки, на ours внутри (это и есть подгонка);")
    L.append("доли измерены разными приборами на разных подмножествах ног, их сумма - эвристика.")
    L.append("ДОЛГ T-576: контроль ленты E4 есть у трёх ног из девяти (AUDCAD, USDJPY, GBPCHF; EURCAD, GBPCAD, GBPNZD, NZDCHF, NZDUSD, USDCAD не измерены: нужны тики Dukascopy за 2022-2026, скачивание только по слову")
    L.append("оператора); не объяснено остаётся наибольшей строкой - его причина не названа ни одним прибором.")
    return "\n".join(L) + "\n"


def run(write: bool = True, e1_path: str | None = None, e2_path: str | None = None, e3_path: str | None = None, portfolio_path: str | None = None,
        windows_path: str | None = None, out_path: str | None = None, e3b_path: str | None = None):
    """(text, written). A missing or empty source: no table, no file."""
    paths = (e1_path or SRC_E1, e2_path or SRC_E2, e3_path or SRC_E3, portfolio_path or ED.SRC_PORTFOLIO, windows_path or ED.SRC_WINDOWS)
    texts = []
    for p in paths:
        if not os.path.exists(p):
            return "НЕТ ИСТОЧНИКА: %s - таблица не строится\n" % p, False
        with io.open(p, encoding="utf-8") as f:
            texts.append(f.read())
    e1, e2, e3 = parse_e1(texts[0]), parse_e2(texts[1]), parse_e3(texts[2])
    eras, windows = ED.parse_portfolio(texts[3]), ED.parse_windows(texts[4])
    if not e1 or not e2 or not e3["legs"] or "M1" not in e3["models"] or ED.OURS not in eras or any(e not in eras for e in OLD) or not windows:
        return ("НЕПОЛНЫЕ ИСТОЧНИКИ: пар E1 %d, клеток E2 %d, ног E3 %d, моделей E3 %d, эпох %s, окон %d - таблица не строится\n" % (len(e1), len(e2), len(e3["legs"]), len(e3["models"]), sorted(eras), len(windows)), False)
    e3b = None
    pb = e3b_path or SRC_E3B
    if os.path.exists(pb):
        with io.open(pb, encoding="utf-8") as f:
            e3b = parse_e3b(f.read())
    text = render(eras, windows, e1, e2, e3, dt.datetime.now().strftime("%d.%m.%Y %H:%M"), e3b, parse_t531_ours(texts[4]))
    if write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, write


# ---------------------------------------------------------------------------------------------------------------- self-test
_E1_SAMPLE = """4. РАЗРЫВ ЧЕМПИОНА ours - эпоха И ЕГО ДОЛИ (метод A - по чемпиону, метод B - по премии пула; доля подгонки = подгонка / весь разрыв; пусто - разрыв меньше порога)
   пара     против  разрыв отношения  эпоха   подгонка  доля A   доля B   ln разрыв пола  эпоха   подгонка  доля A   доля B
   GBPCAD   early             0.170  -0.210     0.380     2.23     0.64           2.303   1.000     1.303     0.57     0.50
   AAABBB   early             0.990   0.295     0.695     0.70        -           2.303   1.500     0.803     0.35     0.20
   ZZZZZZ   early             0.040  -0.093     0.133        -        -           0.030   0.039    -0.009        -        -
   GBPCAD   mid               1.850   0.047     1.803     0.97     0.35           2.708   1.718     0.990     0.37     0.10
   медианы по парам, ours против early (пар 9): доля подгонки в отношении A 0.89, B 0.24; в логарифме пола A 0.38, B 0.04
5. ПРЕДСКАЗАНИЕ predict_1009c (записано 09.10 до счёта) ПРОТИВ ЧИСЕЛ
   GBPCAD   early             9.999   9.999     9.999     9.99     9.99           9.999   9.999     9.999     9.99     9.99
"""

_E2_SAMPLE = """2. ПОЛ ПО ЭПИЗОДАМ: час, когда пол достиг итога; главный эпизод, пол ДО него, доля потрясения; открытые циклы в начале главного эпизода
   нога     эпоха  лет    пол        итог достигнут  событие итога       главный эпизод     пол до   пол/итог  доля    событие эпизода     открытых циклов  старейший (дн)  глубина
   GBPCAD   early  4.53      2 000  2013-08-01      -                   2011-04-26..2011-04-29        800      0.40    0.21  -                                 2              39       14
   GBPCAD   mid    7.28     14 532  2021-02-22      2024-08-05 yen      2020-03-18..2020-03-19      6 518      0.45    0.18  2020-03                           2             336       15
   GBPCAD   ours   4.12        200  2023-09-28      -                   2022-06-28..2022-07-01        100      0.50    0.63  -                                 2               8       10
   AAABBB   early  4.53      1 000  2013-08-01      2024-08-05 yen      2011-04-26..2011-04-29        500      0.50    0.21  -                                 2              39       14
   AAABBB   ours   4.12        100  2023-09-28      -                   2022-06-28..2022-07-01         50      0.50    0.63  -                                 2               8       10
3. КАК РАСТЁТ ПОЛ: доля итогового пола, набранная к 25%, 50%, 75% окна
   GBPCAD   early  9.99      9 999  2013-08-01      -                   2011-04-26..2011-04-29      9 999      9.99    9.99  -                                 2              39       14
"""

_E3_SAMPLE = """4. ЧАСТЬ B - ОКНА: модели логарифма пола чемпиона на признаки окна (эффект ноги вычтен); R2 с выбрасыванием одной ноги
   модель  признаки                          R2 (LOLO)  доля разрыва ours  регистрация
   M1      exc480_q99                             0.32               0.18  до счёта
   M3      все 14 базовых, ridge 10              -0.50               0.17  до счёта
   M1n     nexc480_q99                            0.01               0.02  после мини-прогона
   M1 по ногам (предсказано / факт изменения ln пола ours): GBPCAD -0.50/-2.00; AAABBB +0.30/-1.00; ZZZZZZ -0.10/+0.00
"""

_E3B_SAMPLE = """2. МОДЕЛИ НА ОКНАХ T-531 (эффект ноги вычтен; R2 с выбрасыванием одной ноги)
   модель  признаки                      R2 (LOLO)  доля разрыва ours  окон  примечание
   M1      exc480_q99                        0.32              0.18   168  для сравнения: E3, хвост хода на 480 часов
   U1      uw_8_2880                         0.44              0.28   168  ОСНОВНАЯ (записана до счёта)
   U2      uw_4_2880                            -                 -    17  исследовательская (отбор лучшего из шести завышает R2)
   C1      exc480_q99,uw_8_2880              0.47              0.28   168  хвост хода и время под водой вместе
   U1 по ногам (предсказано / факт изменения ln пола ours): GBPCAD -1.00/-2.00; AAABBB +0.50/-1.00; ZZZZZZ -0.10/+0.00
   M1 по ногам (предсказано / факт изменения ln пола ours): GBPCAD -9.00/-1.00
"""


def _write(d: str, name: str, text: str) -> str:
    p = os.path.join(d, name)
    with io.open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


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

    # numbers and sections
    check(_num("-") is None and _num("0.38") == 0.38 and _num("-0.14") == -0.14, "_num: a dash is None, a number is a float")
    check(_between("a\nS2 x\nb\nc\nS3 y\nd", "S2", "S3") == ["b", "c"] and _between("S2\nb\nc", "S2", "S3") == ["b", "c"] and _between("x\ny", "S2", "S3") == [], "_between: the lines after the header and before the stop, to the end without a stop, empty without a header")
    # E1
    e1 = parse_e1(_E1_SAMPLE)
    check(set(e1) == {("GBPCAD", "early"), ("AAABBB", "early"), ("ZZZZZZ", "early"), ("GBPCAD", "mid")}, "parse_e1: four rows of table 4, the rows of section 5 are not read")
    g = e1[("GBPCAD", "early")]
    check(g["gap_ratio"] == 0.17 and g["era_ratio"] == -0.21 and g["fit_ratio"] == 0.38 and g["sh_a_ratio"] == 2.23 and g["sh_b_ratio"] == 0.64, "parse_e1: the five columns of the yearly ratio")
    check(g["gap_lf"] == 2.303 and g["era_lf"] == 1.0 and g["fit_lf"] == 1.303 and g["sh_a_lf"] == 0.57 and g["sh_b_lf"] == 0.5, "parse_e1: the five columns of the log floor")
    check(e1[("AAABBB", "early")]["sh_b_ratio"] is None and e1[("ZZZZZZ", "early")]["sh_a_lf"] is None and e1[("ZZZZZZ", "early")]["fit_lf"] == -0.009, "parse_e1: a dash is None, a negative number stays")
    check(parse_e1("no table here") == {}, "parse_e1: no table, no rows")
    # E2
    e2 = parse_e2(_E2_SAMPLE)
    check(set(e2) == {("GBPCAD", "early"), ("GBPCAD", "mid"), ("GBPCAD", "ours"), ("AAABBB", "early"), ("AAABBB", "ours")}, "parse_e2: five rows of table 2, the row of section 3 is not read")
    check(e2[("GBPCAD", "early")] == {"floor": 2000, "pre": 800} and e2[("GBPCAD", "mid")] == {"floor": 14532, "pre": 6518}, "parse_e2: thousands written with a space, and an event with a space in it")
    check(e2[("GBPCAD", "ours")] == {"floor": 200, "pre": 100} and e2[("AAABBB", "early")] == {"floor": 1000, "pre": 500}, "parse_e2: small floors")
    check(parse_e2("2. ПОЛ ПО ЭПИЗОДАМ\nnothing\n") == {}, "parse_e2: no rows")
    # E3
    e3 = parse_e3(_E3_SAMPLE)
    check(set(e3["models"]) == {"M1", "M3", "M1n"} and e3["models"]["M1"] == {"feats": "exc480_q99", "r2": 0.32, "share": 0.18, "when": "до счёта"}, "parse_e3: three models, M1 with its columns")
    check(e3["models"]["M3"]["feats"] == "все 14 базовых, ridge 10" and e3["models"]["M3"]["r2"] == -0.5 and e3["models"]["M1n"]["when"] == "после мини-прогона", "parse_e3: a feature list with spaces, a negative R2, the later registration")
    check(e3["legs"] == {"GBPCAD": (-0.5, -2.0), "AAABBB": (0.3, -1.0), "ZZZZZZ": (-0.1, 0.0)}, "parse_e3: predicted / actual per leg with signs")
    check(parse_e3("nothing") == {"models": {}, "legs": {}}, "parse_e3: nothing")
    # E3b
    b3 = parse_e3b(_E3B_SAMPLE)
    check(set(b3["models"]) == {"M1", "U1", "U2", "C1"} and b3["models"]["U1"] == {"feats": "uw_8_2880", "r2": 0.44, "share": 0.28, "n": 168} and b3["models"]["C1"]["feats"] == "exc480_q99,uw_8_2880", "parse_e3b: the model rows with their columns")
    check(b3["models"]["U2"]["r2"] is None and b3["models"]["U2"]["share"] is None and b3["models"]["U2"]["n"] == 17, "parse_e3b: a dash is None")
    check(b3["legs"] == {"GBPCAD": (-1.0, -2.0), "AAABBB": (0.5, -1.0), "ZZZZZZ": (-0.1, 0.0)}, "parse_e3b: predicted / actual of the primary model per leg; the line of M1 is not read")
    check(parse_e3b("nothing") == {"models": {}, "legs": {}} and parse_e3b(_E3_SAMPLE) == {"models": {}, "legs": {}}, "parse_e3b: nothing; the E3 report (rows that end with a registration, not a window count and a note) gives nothing")
    # the shares
    check(close(shock_share(2000, 800, 200, 100), 1.0 - math.log(8.0) / math.log(10.0)), "shock_share: 1 - ln(pre ratio) / ln(floor ratio)")
    check(close(shock_share(1000, 500, 100, 50), 0.0) and shock_share(1000, 500, 100, 5) < 0, "shock_share: the same ratio before and at the end is 0, a smaller ratio before is negative (cutting widens the gap)")
    check(shock_share(100, 50, 100, 50) is None and shock_share(104, 52, 100, 50) is None, "shock_share: no gap or a gap below ln 1.05 has no share")
    check(shock_share(0, 1, 100, 50) is None and shock_share(1000, 0, 100, 50) is None and shock_share(1000, 500, 0, 50) is None and shock_share(1000, 500, 100, -1) is None, "shock_share: a non-positive number has no share")
    check(shock_share(106, 50, 100, 50) is not None, "shock_share: a gap just above ln 1.05 has a share")
    check(shock_share(105, 52.5, 100, 50) is None, "shock_share: a gap of exactly ln 1.05 is not above the bar")
    check(close(regime_share(-0.5, -2.0), 0.25) and close(regime_share(0.3, -1.0), -0.3) and regime_share(-0.1, 0.0) is None and regime_share(None, -1.0) is None and regime_share(-1.0, None) is None, "regime_share: predicted / actual, the wrong sign is negative, nothing for a zero or missing actual")
    check(close(tape_share(0.413, 2.451), math.log(1.413) / 2.451) and close(tape_share(-0.015, 1.389), math.log(0.985) / 1.389) and tape_share(None, 2.0) is None, "tape_share: ln(1 + x) / gap, negative for a lower floor on the old tape, none without a control")
    check(tape_share(0.1, 0.04) is None and tape_share(0.1, None) is None and tape_share(-1.0, 2.0) is None and tape_share(-1.5, 2.0) is None and tape_share(0.1, 0.05) is not None, "tape_share: a gap below ln 1.05, a missing gap and x <= -1 have no share")
    check(tape_share(0.1, MIN_LN) is None, "tape_share: a gap of exactly ln 1.05 is not above the bar")
    # legs_rows
    tape = {"GBPCAD": 0.5}
    rows = legs_rows("early", e1, e2, e3, tape)
    check([r["leg"] for r in rows] == ["AAABBB", "GBPCAD", "ZZZZZZ"], "legs_rows: the legs of the era in the order of the pairs, mid rows are not mixed in")
    rg = {r["leg"]: r for r in rows}["GBPCAD"]
    check(close(rg["gap"], 2.303) and rg["fit_a"] == 0.57 and rg["fit_b"] == 0.5 and close(rg["shock"], 1.0 - math.log(8.0) / math.log(10.0)) and close(rg["regime"], 0.25) and close(rg["tape"], math.log(1.5) / 2.303), "legs_rows: the six numbers of a leg that has every measurement")
    ra = {r["leg"]: r for r in rows}["AAABBB"]
    check(ra["fit_b"] == 0.2 and close(ra["shock"], 0.0) and close(ra["regime"], -0.3) and ra["tape"] is None, "legs_rows: fitting share B 0.2, a zero shock, a wrong-sign regime and no tape control")
    rz = {r["leg"]: r for r in rows}["ZZZZZZ"]
    check(rz["shock"] is None and rz["regime"] is None and rz["fit_a"] is None, "legs_rows: a leg without the E2 cells has no shock; a zero actual has no regime")
    no_ours = {k: v for k, v in e2.items() if k != ("GBPCAD", "ours")}
    check({r["leg"]: r for r in legs_rows("early", e1, no_ours, e3, tape)}["GBPCAD"]["shock"] is None, "legs_rows: the old cell without the cell of ours has no shock")
    no_old = {k: v for k, v in e2.items() if k != ("GBPCAD", "early")}
    check({r["leg"]: r for r in legs_rows("early", e1, no_old, e3, tape)}["GBPCAD"]["shock"] is None, "legs_rows: the cell of ours without the old cell has no shock")
    mids = legs_rows("mid", e1, e2, e3, tape)
    check([r["leg"] for r in mids] == ["GBPCAD"] and mids[0]["shock"] is not None, "legs_rows: mid has one leg here")
    check(legs_rows("early", {("X", "early"): dict(g, gap_lf=None)}, e2, e3, tape) == [], "legs_rows: a pair without the log gap is left out")
    # column / summarise / split
    col = column([{"x": 1.0}, {"x": 9.0}, {"x": None}, {"x": 2.0}], "x")
    check(col == {"med": 2.0, "lo": 1.0, "hi": 9.0, "n": 3}, "column: median (not the mean 4), min, max and the count without the Nones")
    check(_f(None) == "-" and _f(float("nan")) == "-" and _f(0.456) == "0.46" and _f(-0.0) == "0.00" and _f(0.5, "%.3f") == "0.500" and _f(None, none="?") == "?", "_f: a dash for None and nan, rounding, no negative zero, the format and the placeholder")
    check(_n(1234567) == "1 234 567" and _n(999.6) == "1 000", "_n: thousands with a space, rounded")
    check(column([{"x": None}], "x") == {"med": None, "lo": None, "hi": None, "n": 0} and column([], "x")["n"] == 0, "column: no values")
    sm = summarise(rows, 0.18)
    check(sm["regime_pooled"] == 0.18 and sm["fit_a"]["n"] == 2 and close(sm["fit_a"]["med"], 0.46) and sm["tape"]["n"] == 1 and sm["gap"]["n"] == 3, "summarise: the columns and the pooled regime share")
    base_split = {"fit_a": {"med": 0.38}, "fit_b": {"med": 0.04}, "shock": {"med": -0.2}, "regime_pooled": 0.18, "tape": {"med": 0.05}}
    sp = split(base_split)
    check(close(sp["sum_A"], 0.38 + 0.18 + 0.05) and close(sp["left_A"], 1.0 - 0.61) and close(sp["sum_B"], 0.04 + 0.18 + 0.05) and close(sp["left_B"], 0.73), "split: a negative shock counts as 0, the sums and what is left under both methods")
    check(sp["parts"]["потрясение"] == 0.0 and sp["parts"]["подгонка A"] == 0.38, "split: the clipped parts")
    sq = split(dict(base_split, shock={"med": 0.1}))
    check(close(sq["sum_A"], 0.38 + 0.1 + 0.18 + 0.05) and close(sq["sum_B"], 0.04 + 0.1 + 0.18 + 0.05) and close(sq["left_A"], 0.29), "split: a positive shock, the regime and the tape are all in the sums")
    sn = split({"fit_a": {"med": None}, "fit_b": {"med": 0.5}, "shock": {"med": None}, "regime_pooled": None, "tape": {"med": None}})
    check(sn["sum_A"] == 0 and sn["left_A"] == 1.0 and close(sn["sum_B"], 0.5) and sn["parts"]["лента"] is None, "split: nothing measured leaves the whole gap")
    # judge
    base = {"fit_a": {"med": 0.38}, "fit_b": {"med": 0.04}, "shock": {"med": -0.2}, "regime_pooled": 0.18, "tape": {"med": 0.05}}
    j = judge(base)
    check(j["largest"] == "подгонка" and j["dominant"] == [] and j["items"] == {"подгонка": True, "потрясение": False, "режим": False, "лента": False, "нет доминирующей": True} and close(j["left"], 0.39),
          "judge: fitting is the largest, nothing dominates (0.38 <= 0.40), both items are true, 0.39 is left")
    j2 = judge(dict(base, fit_a={"med": 0.41}))
    check(j2["dominant"] == ["подгонка"] and j2["items"]["нет доминирующей"] is False and j2["items"]["подгонка"] is True, "judge: a share above 0.40 dominates")
    j2b = judge(dict(base, fit_a={"med": 0.40}))
    check(j2b["dominant"] == [] and j2b["items"]["нет доминирующей"] is True, "judge: exactly 0.40 does not dominate")
    j3 = judge(dict(base, fit_a={"med": 0.1}, regime_pooled=0.3))
    check(j3["largest"] == "режим" and j3["items"]["режим"] and not j3["items"]["подгонка"], "judge: the regime can be the largest")
    j4 = judge(dict(base, shock={"med": 0.5}))
    check(j4["largest"] == "потрясение" and j4["dominant"] == ["потрясение"], "judge: a shock share of 0.5 is the largest and dominates")
    j5 = judge({"fit_a": {"med": None}, "fit_b": {"med": None}, "shock": {"med": -0.3}, "regime_pooled": None, "tape": {"med": None}})
    check(j5["largest"] == "потрясение" and j5["shares"]["потрясение"] == 0.0 and j5["left"] == 1.0, "judge: a lone clipped zero is still the largest of the known, and everything is left")
    j6 = judge({"fit_a": {"med": None}, "fit_b": {"med": None}, "shock": {"med": None}, "regime_pooled": None, "tape": {"med": None}})
    check(j6["largest"] is None and j6["items"]["нет доминирующей"] is True, "judge: nothing known has no largest")
    # window table
    ours_legs = {"GBPCAD": {"income": 400, "floor": 200, "ratio": 0.5, "cycles": 25}, "AAABBB": {"income": 800, "floor": 100, "ratio": 2.0, "cycles": 15}, "NOWIN": {"income": 1, "floor": 1, "ratio": 1.0, "cycles": 1}}
    wins = ED.parse_windows(ED._SAMPLE_WIN)
    wt = window_table(wins, ours_legs, 4.0)
    check([r["leg"] for r in wt] == ["AAABBB", "GBPCAD"], "window_table: the legs with windows, in order, a leg without windows is skipped")
    wa = {r["leg"]: r for r in wt}["AAABBB"]
    check(wa["n"] == 4 and wa["floor_ours"] == 100 and wa["floor_min"] == 500 and wa["floor_med"] == 2850.0 and wa["n_floor_le"] == 0, "window_table: AAABBB has 4 windows, the smallest floor 500, median 2850, none as low as ours")
    check(close(wa["floor_q90"], 8499.3, 1e-6) and wa["ratio_ours"] == 2.0 and close(wa["ratio_med"], 0.25) and wa["ratio_max"] == 0.4 and wa["n_ratio_ge"] == 0, "window_table: q90 of the floors (5000 + 0.7 x 4999), ratio median 0.25, max 0.4, no window with the ratio of ours")
    check(wa["inc_ours"] == 200.0 and close(wa["inc_med"], statistics.median(w["income"] / w["years"] for w in wins if w["leg"] == "AAABBB")) and wa["cyc_ours"] == 15 and wa["cyc_med"] == 115.0, "window_table: income per year of ours, the median of the windows, cycles")
    wc = {r["leg"]: r for r in wt}["GBPCAD"]
    check(wc["n"] == 2 and wc["n_floor_le"] == 0 and wc["floor_min"] == 9000 and wc["n_ratio_ge"] == 0, "window_table: GBPCAD has two windows")
    skew_w = [{"leg": "GBPCAD", "years": 4.0, "income": 4, "floor": 500, "ratio": r, "trades": 1} for r in (0.1, 0.2, 0.9)]
    check(close(window_table(skew_w, ours_legs, 4.0)[0]["ratio_med"], 0.2), "window_table: the median (0.2), not the mean (0.4), of the yearly ratios of the windows")
    near = window_table([{"leg": "GBPCAD", "years": 4.0, "income": 1, "floor": 200, "ratio": 0.5, "trades": 1}, {"leg": "GBPCAD", "years": 4.0, "income": 1, "floor": 201, "ratio": 0.6, "trades": 1},
                         {"leg": "GBPCAD", "years": 4.0, "income": 1, "floor": 199, "ratio": 0.4, "trades": 1}], ours_legs, 4.0)
    check(near[0]["n_floor_le"] == 2 and near[0]["n_ratio_ge"] == 2, "window_table: a window with the same floor (or ratio) as ours counts as as good")
    # render and run on synthetic reports
    eras = ED.parse_portfolio(ED._SAMPLE_PORT)
    text = render(eras, wins, e1, e2, e3, "09.10.2026 12:00")
    head = text.split("\n")
    check(any("ПРОИСХОЖДЕНИЕ:" in h for h in head[:8]) and head[0].startswith("T-576 / E5"), "render: the provenance stamp is in the first 8 lines (T-279)")
    check("доход/пол" not in text, "the words of the table lint are not printed outside the helper")
    check(not re.search(r"[−×≈≤≥±]", text), "render: no typographic math signs")
    for tag in ("1. ЧТО ОБЪЯСНЯЕМ", "2. ДОЛИ ПО НОГАМ, EARLY", "3. ДОЛИ ПО НОГАМ, MID", "4. СВОДКА ДОЛЕЙ", "5. OURS ПРОТИВ КАЖДОГО СТАРОГО ОКНА", "6. ПРЕДСКАЗАНИЕ predict_1009f", "7. МЕТРИКИ", "ГРАНИЦА КОРПУСА", "ДОЛГ T-576"):
        check(tag in text, "render: the section '%s' is there" % tag)
    check("пол 3 000 против 300 у ours: в 10.00 раза выше, ln = 2.303; циклов 30 против 40" in text, "render: the portfolio line of the early era (floor ratio and its log, cycles)")
    check("пол ours ниже КАЖДОГО старого окна у 2 ног из 2 (AAABBB, GBPCAD); отношение ours выше КАЖДОГО старого окна у 2 из 2 (AAABBB, GBPCAD)" in text, "render: the verdict line of the windows")
    check("наибольшая из долей: подгонка (0.46)" in text, "render: the largest share, with its number")
    check(re.search(r"подгонка\s+ждали 35%: СБЫЛОСЬ", text) is not None and re.search(r"потрясение\s+ждали 30%: ПРОМАХ", text) is not None
          and re.search(r"нет доминирующей\s+ждали 10%: ПРОМАХ", text) is not None, "render: fitting is the largest (true), the shock is not (miss), and 0.46 dominates so 'no dominant' misses")
    row_gc = [ln for ln in head if ln.startswith("   GBPCAD ") and " / 25" in ln]
    check(len(row_gc) == 2 and all(r.rstrip().endswith("20 / 25") for r in row_gc), "render: the cycles column of the early and the mid tables is old era / ours (20 / 25)")
    check(head[1].startswith("ПРОИСХОЖДЕНИЕ:") and "окон T-531 6" in head[1] and "ног 3" in head[1], "render: the stamp counts the windows (6) and the legs of the tables (3, the leg with a tiny gap included)")
    real_tape = dict(TAPE_FLOOR)
    globals()["TAPE_FLOOR"] = {"GBPCAD": 0.5}
    try:
        t_tape = render(eras, wins, e1, e2, e3, "09.10.2026 12:00")
    finally:
        globals()["TAPE_FLOOR"] = real_tape
    row_t = [ln for ln in t_tape.split("\n") if ln.startswith("   GBPCAD ") and " / 25" in ln]
    check(len(row_t) == 2 and " 0.18  " in row_t[0] and " 0.15  " in row_t[1], "render: a leg that has the tape control shows its share in both tables (ln 1.5 / 2.303 = 0.18 early, ln 1.5 / 2.708 = 0.15 mid)")
    more = wins + [{"leg": "GBPCAD", "start": "2016-01-20", "end": "2020-02-25", "years": 4.1, "income": 9, "floor": 150, "ratio": 0.6, "trades": 99, "events": "-"},
                   {"leg": "AAABBB", "start": "2016-01-20", "end": "2020-02-25", "years": 4.1, "income": 9, "floor": 50, "ratio": 0.1, "trades": 99, "events": "-"}]
    t_more = render(eras, more, e1, e2, e3, "09.10.2026 12:00")
    check("пол ours ниже КАЖДОГО старого окна у 0 ног из 2 (-); отношение ours выше КАЖДОГО старого окна у 1 из 2 (AAABBB)" in t_more,
          "render: a window with a lower floor and a higher ratio takes GBPCAD out of both lists, a window with a lower floor and a LOWER ratio takes AAABBB out of the first only")
    check(len([ln for ln in head if ln.startswith("   GBPCAD ") or ln.startswith("   AAABBB ")]) >= 4, "render: the legs are in the tables")
    check("СБЫЛОСЬ" in text and "ПРОМАХ" in text, "render: the prediction lines carry both words")
    check(re.search(r"режим, общая доля M1\s+0\.18 ", text) is not None, "render: the pooled regime share is printed")
    check(re.search(r"НЕ ОБЪЯСНЕНО, метод A\s+0\.\d\d ", text) is not None and re.search(r"НЕ ОБЪЯСНЕНО, метод B\s+0\.\d\d", text) is not None, "render: both unexplained parts are printed")
    check("R2 модели M1 (хвост хода на 480 часов) с выбрасыванием ноги: 0.32" in text, "render: the R2 of M1 in the list of the new metrics comes from the E3 report")
    # section 4b: the regime of the primary model of E3b
    t_b = render(eras, wins, e1, e2, e3, "09.10.2026 12:00", b3)
    lines_b = [ln for ln in t_b.split("\n") if ln.startswith("   --- ") and "режим по ногам" in ln]
    check("4b. ЧУВСТВИТЕЛЬНОСТЬ К МОДЕЛИ РЕЖИМА" in t_b and "4b." not in text and "T576_underwater.txt" in t_b.split("\n")[1] and "T576_underwater.txt" not in text.split("\n")[1], "render: section 4b and the name of the E3b report in the stamp appear only when the E3b report is given")
    check("режим, общая доля: M1 0.18 (R2 0.32); U1 0.28 (R2 0.44)" in t_b, "render 4b: the pooled shares and the R2 of M1 and U1")
    check(len(lines_b) == 2 and lines_b[0].startswith("   --- early ---") and lines_b[1].startswith("   --- mid ---"), "render 4b: an early line and a mid line")
    check("режим по ногам: медиана 0.00 (от -0.50 до 0.50, ног 2)" in lines_b[0] and "режим по ногам: медиана 0.50 (от 0.50 до 0.50, ног 1)" in lines_b[1], "render 4b: the per-leg regime shares are those of U1 (predicted / actual), a leg with a zero actual change has none")
    check("сумма измеренного A 0.79, B 0.68; НЕ ОБЪЯСНЕНО A 0.21, B 0.32" in lines_b[0], "render 4b early: fitting 0.46 / 0.35, shock 0.05, regime 0.28: the sums and what is left")
    check("сумма измеренного A 0.68, B 0.41; НЕ ОБЪЯСНЕНО A 0.32, B 0.59" in lines_b[1], "render 4b mid: fitting 0.37 / 0.10, shock 0.03, regime 0.28: the sums and what is left")
    summ_chk = {"early": summarise(legs_rows("early", e1, e2, e3, TAPE_FLOOR), 0.18), "mid": summarise(legs_rows("mid", e1, e2, e3, TAPE_FLOOR), 0.18)}
    check(sensitivity_lines(summ_chk, e1, e2, e3, None) == [] and sensitivity_lines(summ_chk, e1, e2, e3, {"models": {}, "legs": b3["legs"]}) == [] and sensitivity_lines(summ_chk, e1, e2, e3, {"models": b3["models"], "legs": {}}) == []
          and sensitivity_lines(summ_chk, e1, e2, e3, {"models": {"U1": dict(b3["models"]["U1"], share=None)}, "legs": b3["legs"]}) == [], "sensitivity_lines: nothing without E3b, without its primary model, without legs or without its share")
    check(len(sensitivity_lines(summ_chk, e1, e2, e3, b3)) == 5 and sensitivity_lines(summ_chk, e1, e2, e3, b3)[-1] == "", "sensitivity_lines: a header, the shares, two eras and a blank line")
    check("без обнуления отрицательных долей A 0.21, B 0.32" in lines_b[0] and "без обнуления отрицательных долей A 0.32, B 0.59" in lines_b[1], "render 4b: the unclipped unexplained parts (no negative share in this world, so they equal the clipped ones)")
    # the unclipped sums, the clipped helper and the gap-weighted aggregator
    neg = {"fit_a": {"med": 0.38}, "fit_b": {"med": 0.04}, "shock": {"med": -0.2}, "regime_pooled": 0.18, "tape": {"med": 0.05}}
    sr = split_raw(neg)
    check(close(sr["sum_A"], 0.41) and close(sr["left_A"], 0.59) and close(sr["sum_B"], 0.07) and close(sr["left_B"], 0.93), "split_raw: a negative share stays negative: 0.38 - 0.2 + 0.18 + 0.05 = 0.41, 0.04 - 0.2 + 0.18 + 0.05 = 0.07")
    check(close(split_raw({"fit_a": {"med": None}, "fit_b": {"med": 0.5}, "shock": {"med": None}, "regime_pooled": None, "tape": {"med": None}})["sum_A"], 0.0) and close(split_raw({"fit_a": {"med": None}, "fit_b": {"med": 0.5}, "shock": {"med": None}, "regime_pooled": None, "tape": {"med": None}})["sum_B"], 0.5), "split_raw: a missing share counts as 0")
    check(left_of(0.4, -0.2, None, 0.1) == (0.5, 0.5) and left_of() == (0.0, 1.0) and left_of(None, None) == (0.0, 1.0), "left_of: negative and missing parts count as 0")
    rows_p = [{"leg": "A", "gap": 2.0, "fit_a": 0.5, "fit_b": 0.1, "shock": 0.0, "regime": None, "tape": None}, {"leg": "B", "gap": 1.0, "fit_a": 0.2, "fit_b": None, "shock": -0.3, "regime": None, "tape": 0.1},
              {"leg": "C", "gap": 0.03, "fit_a": 0.9, "fit_b": 0.9, "shock": 0.9, "regime": None, "tape": 0.9}, {"leg": "D", "gap": None, "fit_a": 0.9, "fit_b": 0.9, "shock": 0.9, "regime": None, "tape": 0.9},
              {"leg": "E", "gap": MIN_LN, "fit_a": 0.9, "fit_b": 0.9, "shock": 0.9, "regime": None, "tape": 0.9}]
    pg = pooled_by_gap(rows_p, {"A": -0.4, "B": 0.1, "C": -5.0, "E": 3.0, "Z": 7.0})
    check(pg["n"] == 2 and close(pg["gap"], 3.0) and close(pg["fit_a"], 0.4) and close(pg["fit_b"], 0.1) and close(pg["shock"], -0.1) and close(pg["tape"], 0.1) and close(pg["regime"], 0.1),
          "pooled_by_gap: legs with a gap above the bar only (C is below, D has none, E is exactly on it); every share is the sum of share x gap over the sum of the gaps of the legs that have it; the regime is minus the sum of the predicted changes over the gaps")
    pe = pooled_by_gap([], {"A": 1.0})
    check(pe == {"n": 0, "gap": 0, "fit_a": None, "fit_b": None, "shock": None, "tape": None, "regime": None}, "pooled_by_gap: no legs, no shares")
    check(pooled_by_gap(rows_p, {})["regime"] is None and pooled_by_gap(rows_p, {"C": -1.0})["regime"] is None, "pooled_by_gap: no predicted change for a usable leg, no regime")
    check(close(pooled_by_gap(rows_p, {"A": -0.4})["regime"], 0.2), "pooled_by_gap: the regime uses the gaps of the legs that have a prediction only (0.4 over 2.0, not over 3.0)")
    pl = pooled_lines({era: legs_rows(era, e1, e2, e3, TAPE_FLOOR) for era in OLD}, e3, b3)
    check(pl and pl[0].startswith("4c. ТОТ ЖЕ СЧЁТ, ВЗВЕШЕННЫЙ РАЗРЫВОМ") and pl[-1] == "", "pooled_lines: the header and a blank line")
    check("   --- early --- ног 2, сумма ln разрывов 4.606; подгонка A 0.46, B 0.35; потрясение 0.05; лента -" in pl, "pooled_lines early: two legs above the bar, fitting and shock of the sample, no tape")
    check("   режим M1 0.04; сумма измеренного A 0.55, B 0.44; НЕ ОБЪЯСНЕНО A 0.45, B 0.56" in pl and "   режим U1 0.11; сумма измеренного A 0.62, B 0.51; НЕ ОБЪЯСНЕНО A 0.38, B 0.49" in pl, "pooled_lines early: the regime of the era from the predicted changes of M1 and of U1")
    check("   --- mid --- ног 1, сумма ln разрывов 2.708; подгонка A 0.37, B 0.10; потрясение 0.03; лента -" in pl and "   режим M1 0.18; сумма измеренного A 0.58, B 0.31; НЕ ОБЪЯСНЕНО A 0.42, B 0.69" in pl
          and "   режим U1 0.37; сумма измеренного A 0.76, B 0.49; НЕ ОБЪЯСНЕНО A 0.24, B 0.51" in pl, "pooled_lines mid: one leg, the regime against the gap of the mid era")
    check(pooled_lines({era: legs_rows(era, e1, e2, e3, TAPE_FLOOR) for era in OLD}, {"models": {}, "legs": {}}, None) == [] and len(pooled_lines({era: legs_rows(era, e1, e2, e3, TAPE_FLOOR) for era in OLD}, e3, None)) == 6, "pooled_lines: no model with legs, nothing; M1 alone: a header, two lines for each of two eras and a blank line")
    check("4c. ТОТ ЖЕ СЧЁТ, ВЗВЕШЕННЫЙ РАЗРЫВОМ" in text and "режим U1" not in text and "режим U1" in t_b, "render: section 4c is in the report; the line of U1 only when the E3b report is given")
    check("   НЕ ОБЪЯСНЕНО без обнуления, метод A" in text and re.search(r"НЕ ОБЪЯСНЕНО без обнуления, метод A\s+0\.\d\d ", text) is not None, "render: the unclipped unexplained part is printed in the summary of each era")
    neg_summ = {k: {"med": v, "lo": v, "hi": v, "n": 3} for k, v in (("fit_a", 0.38), ("fit_b", 0.04), ("shock", -0.5), ("regime", 0.2), ("tape", 0.05))}
    neg_summ["regime_pooled"] = 0.18
    st = "\n".join(_summary_table("early", neg_summ))
    check(re.search(r"НЕ ОБЪЯСНЕНО, метод A\s+0\.39 ", st) is not None and re.search(r"НЕ ОБЪЯСНЕНО без обнуления, метод A\s+0\.89 ", st) is not None and "метод B 1.23" in st,
          "_summary_table: a shock of -0.5 is thrown away in the clipped line (1 - 0.38 - 0.18 - 0.05 = 0.39) and kept in the line without clipping (1 - 0.38 + 0.5 - 0.18 - 0.05 = 0.89; B: 1.23)")
    summ_neg = {era: dict(summ_chk[era], shock={"med": -0.5, "lo": -0.5, "hi": -0.5, "n": 1}) for era in OLD}
    sl_neg = sensitivity_lines(summ_neg, e1, e2, e3, b3)
    check("без обнуления отрицательных долей A 0.76, B 0.87" in sl_neg[2] and "НЕ ОБЪЯСНЕНО A 0.26, B 0.37" in sl_neg[2], "sensitivity_lines: with a shock of -0.5 the clipped unexplained part is 0.26 / 0.37 and the unclipped one 0.76 / 0.87 (early, regime of U1 0.28)")
    # T-531: the floor of our era in its own table
    t531_txt = "ЦЕНА КАПИТАЛА: доля окон при депозите m x пол ours\n   нога      пол ours |     x1     x2 | q90\n   GBPCAD        6771 |     0%     0% | x14.7\n   AAABBB         200 |    10%    20% | x2.0\n\nдальше\n   ZZZZZZ 5 | 1\n"
    check(parse_t531_ours(t531_txt) == {"GBPCAD": 6771, "AAABBB": 200} and parse_t531_ours("   GBPCAD 5 | 1\n") == {} and parse_t531_ours("") == {}, "parse_t531_ours: the rows of the table of the capital price up to the blank line; nothing without the header")
    oc = ours_consistency({"GBPCAD": {"floor": 200}, "AAABBB": {"floor": 100}, "NOFLOOR": {"floor": 0}}, {"GBPCAD": 230, "AAABBB": 99, "NOFLOOR": 5, "OTHER": 7})
    check([r[0] for r in oc] == ["GBPCAD", "AAABBB"] and close(oc[0][1], 0.15) and close(oc[1][1], -0.01), "ours_consistency: the relative difference T-531 against T-508, largest first, legs without a floor or in one table only are left out")
    oc2 = ours_consistency({"GBPCAD": {"floor": 200}, "AAABBB": {"floor": 100}}, {"GBPCAD": 170, "AAABBB": 101})
    check([r[0] for r in oc2] == ["GBPCAD", "AAABBB"] and close(oc2[0][1], -0.15), "ours_consistency: the order is by the absolute difference: -15% comes before +1%")
    t_c = render(eras, wins, e1, e2, e3, "09.10.2026 12:00", None, {"GBPCAD": 230, "AAABBB": 99})
    check("наибольшее расхождение +15.0% у GBPCAD, у остальных 1 ног до 1.0% по модулю" in t_c and "наибольшее расхождение" not in text, "render: the line of the two floors of our era appears only when T-531 gives them")
    t_c1 = render(eras, wins, e1, e2, e3, "09.10.2026 12:00", None, {"GBPCAD": 230})
    check("наибольшее расхождение +15.0% у GBPCAD, у остальных 0 ног до 0.0% по модулю" in t_c1, "render: with one leg only, the others are zero legs and 0.0%")
    with tempfile.TemporaryDirectory() as d:
        src = [_write(d, "e1.txt", _E1_SAMPLE), _write(d, "e2.txt", _E2_SAMPLE), _write(d, "e3.txt", _E3_SAMPLE), _write(d, "port.txt", ED._SAMPLE_PORT), _write(d, "win.txt", ED._SAMPLE_WIN)]
        kw = dict(e1_path=src[0], e2_path=src[1], e3_path=src[2], portfolio_path=src[3], windows_path=src[4], e3b_path=os.path.join(d, "no_e3b.txt"))
        out = os.path.join(d, "out.txt")
        t, w = run(write=True, out_path=out, **kw)
        check(w is True and os.path.exists(out) and io.open(out, encoding="utf-8").read() == t and t.startswith("T-576 / E5"), "run(): builds the report and writes the file")
        out2 = os.path.join(d, "out2.txt")
        t2, w2 = run(write=False, out_path=out2, **kw)
        check(w2 is False and not os.path.exists(out2) and t2.startswith("T-576 / E5"), "run(write=False): the text and no file")
        t3, w3 = run(write=True, out_path=os.path.join(d, "no.txt"), **dict(kw, e2_path=os.path.join(d, "missing.txt")))
        check(w3 is False and t3.startswith("НЕТ ИСТОЧНИКА") and "missing.txt" in t3 and not os.path.exists(os.path.join(d, "no.txt")), "run(): a missing source names the file, builds nothing")
        bare = _write(d, "bare.txt", "nothing\n")
        t4, w4 = run(write=True, out_path=os.path.join(d, "no2.txt"), **dict(kw, e3_path=bare))
        check(w4 is False and t4.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ") and "ног E3 0" in t4 and not os.path.exists(os.path.join(d, "no2.txt")), "run(): a source without rows says what is missing, builds nothing")
        no_m1 = _write(d, "nom1.txt", "\n".join(ln for ln in _E3_SAMPLE.split("\n") if not (ln.startswith("   M1 ") and "по ногам" not in ln)))
        t5, w5 = run(write=False, **dict(kw, e3_path=no_m1))
        check(w5 is False and t5.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ"), "run(): without the model M1 the table is not built")
        e3b_f = _write(d, "e3b.txt", _E3B_SAMPLE)
        tb1, _wb1 = run(write=False, **dict(kw, e3b_path=e3b_f))
        check("4b. ЧУВСТВИТЕЛЬНОСТЬ К МОДЕЛИ РЕЖИМА" in tb1 and "T576_underwater.txt" in tb1.split("\n")[1] and "4b." not in t2, "run(): the E3b report given adds section 4b and its name in the stamp; without it there is neither")
        win_t531 = _write(d, "win_t531.txt", ED._SAMPLE_WIN + "\nЦЕНА КАПИТАЛА: доля окон при депозите m x пол ours\n   нога      пол ours |     x1 | q90\n   GBPCAD         230 |     0% | x1.0\n   AAABBB          99 |     0% | x1.0\n")
        tc, _wc = run(write=False, **dict(kw, windows_path=win_t531))
        check("наибольшее расхождение +15.0% у GBPCAD, у остальных 1 ног до 1.0% по модулю" in tc and "наибольшее расхождение" not in t2 and tc.startswith("T-576 / E5"), "run(): the table of the capital price of the windows report feeds the line of the two floors of our era")
        t7, w7 = run(write=False, **dict(kw, windows_path=_write(d, "nowin.txt", "nothing\n")))
        check(w7 is False and t7.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ") and "окон 0" in t7, "run(): a windows report without windows is incomplete")
        t6, w6 = run(write=False, **dict(kw, portfolio_path=_write(d, "short.txt", "ЭПОХА ours, общее окно 2020-01-01..2024-01-01 (4.0 лет), ног 0\n")))
        check(w6 is False and t6.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ"), "run(): a portfolio without the old eras is incomplete")
        # main, with run() replaced so that the real report is never touched
        calls = []
        real_run = globals()["run"]
        globals()["run"] = lambda **kw: (calls.append(kw) or ("TEXT\n", kw["write"]))
        try:
            outs = []
            for argv in (["--report", "--no-write"], ["--report"], []):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = main(argv)
                outs.append((rc, buf.getvalue()))
        finally:
            globals()["run"] = real_run
        check(calls == [{"write": False}, {"write": True}] and [o[0] for o in outs] == [0, 0, 0], "main(): --no-write gives write=False, --report gives write=True, no flag runs nothing")
        check("TEXT" in outs[0][1] and "[written]" not in outs[0][1] and "[written]" in outs[1][1] and "usage" in outs[2][1], "main(): the text is printed, the 'written' line only when a file was written, no flag prints the help")
    # the constants
    check(set(TAPE_FLOOR) == {"AUDCAD", "USDJPY", "GBPCHF"} and TAPE_FLOOR["AUDCAD"] == 0.413 and TAPE_FLOOR["USDJPY"] == 0.068 and TAPE_FLOOR["GBPCHF"] == -0.015 and TAPE_REF == {"EURUSD": 0.083}, "the tape control is the FINDINGS T-414.1 numbers")
    check(abs(sum(p for _n_, p in PREDICTED) - 1.0) < 1e-12 and [k for k, _p in PREDICTED] == ["подгонка", "потрясение", "режим", "лента", "нет доминирующей"], "PREDICTED: the five options of predict_1009f add up to 100%")
    check(DOMINANT == 0.40 and abs(MIN_LN - math.log(1.05)) < 1e-12, "DOMINANT and MIN_LN are the registered values")
    for b in bad:
        print("FAIL:", b)
    print("t576_attribution self-test: %s (%d checks)" % ("OK" if not bad else "FAILED %d" % len(bad), n[0]))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        text, wrote = run(write=not a.no_write)
        print(text)
        if wrote:
            print("[written] %s" % OUT_TXT)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
